import csv

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from apps.core.models import Categoria, Temporada
from apps.usuarios.mixins import con_permiso

from .forms import AlumnoForm, ImportarCSVForm, InscripcionForm, TutorFormSet
from .importador import procesar_csv
from .models import Alumno, Inscripcion


class AlumnoListView(LoginRequiredMixin, ListView):
    model = Alumno
    template_name = "padron/lista.html"
    context_object_name = "jugadores"
    paginate_by = 50

    def get_queryset(self):
        qs = Alumno.objects.prefetch_related("fichas_medicas", "inscripciones__categoria")

        usuario = self.request.user
        temporada = Temporada.vigente()

        # El profesor ve solo sus categorías.
        if usuario.es_profesor:
            qs = qs.filter(
                inscripciones__categoria__profesor=usuario,
                inscripciones__activa=True,
            ).distinct()

        buscar = self.request.GET.get("q", "").strip()
        if buscar:
            qs = qs.filter(
                Q(apellido__icontains=buscar)
                | Q(nombre__icontains=buscar)
                | Q(dni__icontains=buscar)
            )

        categoria = self.request.GET.get("categoria")
        if categoria:
            qs = qs.filter(inscripciones__categoria_id=categoria, inscripciones__activa=True)

        estado = self.request.GET.get("estado", "activo")
        if estado in ("activo", "baja"):
            qs = qs.filter(estado=estado)

        medico = self.request.GET.get("medico")
        if medico == "faltante":
            # Las tres formas de no poder competir, juntas: es la pregunta que
            # se hace de verdad antes de un partido.
            ids = [
                a.pk
                for a in qs
                if a.estado_medico in ("sin_ficha", "vencida", "no_apta")
            ]
            qs = qs.filter(pk__in=ids)
        elif medico:
            ids = [a.pk for a in qs if a.estado_medico == medico]
            qs = qs.filter(pk__in=ids)

        return qs.distinct()

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        temporada = Temporada.vigente()
        categorias = Categoria.objects.filter(activa=True)
        if temporada:
            categorias = categorias.filter(temporada=temporada)
        if self.request.user.es_profesor:
            categorias = categorias.filter(profesor=self.request.user)
        ctx["categorias"] = categorias.order_by("orden", "nombre")
        ctx["filtros"] = self.request.GET
        return ctx


class AlumnoDetailView(LoginRequiredMixin, DetailView):
    """
    La ficha individual. Acá converge todo: datos personales, tutores, apto
    médico, categorías, y más adelante cuotas, asistencia y convocatorias.
    """

    model = Alumno
    template_name = "padron/detalle.html"
    context_object_name = "jugador"

    def get_queryset(self):
        # La lista ya filtraba por categoría, pero la ficha no: un profe de
        # Sub-15 podía abrir la de una de Mayores cambiando el número en la
        # URL. Son datos de menores, así que el filtro va también acá.
        qs = super().get_queryset()
        if self.request.user.es_profesor:
            qs = qs.filter(
                inscripciones__categoria__profesor=self.request.user,
                inscripciones__activa=True,
            ).distinct()
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        jugador = self.object
        ctx["ficha"] = jugador.ficha_medica_actual
        ctx["historial_fichas"] = jugador.fichas_medicas.all()[:5]
        ctx["inscripciones"] = jugador.inscripciones.select_related(
            "categoria", "categoria__temporada"
        ).order_by("-categoria__temporada__anio")
        ctx["form_inscripcion"] = InscripcionForm()
        if self.request.user.puede_editar("padron"):
            from apps.usuarios.models import Usuario

            ctx["cuenta_portal"] = Usuario.objects.filter(jugador=jugador).first()
        if self.request.user.puede_editar("medico"):
            from apps.medico.models import AptoEnviado

            ctx["apto_pendiente"] = jugador.aptos_enviados.filter(
                estado=AptoEnviado.Estado.PENDIENTE
            ).first()

        # Lo económico no lo ve el profesor: ni se consulta.
        if self.request.user.ve_datos_economicos:
            from apps.cuotas.models import Cuota

            cuotas = list(
                Cuota.objects.con_saldo()
                .filter(inscripcion__alumno=jugador)
                .select_related("inscripcion__categoria")
                .prefetch_related("pagos")
                .order_by("-periodo")
            )
            from apps.cuotas.whatsapp import link_recordatorio

            impagas = [c for c in cuotas if not c.exenta and c.saldo > 0]
            ctx["cuotas"] = cuotas
            ctx["deuda_total"] = sum((c.saldo for c in impagas), 0)
            ctx["cuotas_impagas"] = len(impagas)
            # El libre deuda mira solo lo vencido: lo emitido que no venció
            # todavía no es deuda.
            hoy = timezone.localdate()
            ctx["deuda_vencida"] = sum(
                (c.saldo for c in impagas if c.vencimiento < hoy), 0
            )
            ctx["whatsapp_deuda"] = link_recordatorio(jugador, sorted(impagas, key=lambda c: c.periodo))
            ctx["ultimo_recordatorio"] = jugador.recordatorios_deuda.select_related("enviado_por").first()
        return ctx


class AlumnoCreateView(con_permiso("padron"), CreateView):
    model = Alumno
    form_class = AlumnoForm
    template_name = "padron/form.html"
    extra_context = {"titulo": "Nuevo jugador"}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["formset_tutores"] = (
            TutorFormSet(self.request.POST) if self.request.POST else TutorFormSet()
        )
        return ctx

    def form_valid(self, form):
        # Antes se guardaba el jugador aunque el tutor tuviera un error, y el
        # tutor se perdía sin aviso. Ahora, si algo falla, no se guarda nada y
        # se muestra qué corregir.
        formset = TutorFormSet(self.request.POST)
        if not formset.is_valid():
            return _con_errores_de_tutores(self, form, formset)
        with transaction.atomic():
            self.object = form.save()
            formset.instance = self.object
            formset.save()
        messages.success(self.request, f"{self.object} quedó cargado en el padrón.")
        return redirect(self.object.get_absolute_url())


class AlumnoUpdateView(con_permiso("padron"), UpdateView):
    model = Alumno
    form_class = AlumnoForm
    template_name = "padron/form.html"
    extra_context = {"titulo": "Editar jugador"}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["formset_tutores"] = (
            TutorFormSet(self.request.POST, instance=self.object)
            if self.request.POST
            else TutorFormSet(instance=self.object)
        )
        return ctx

    def form_valid(self, form):
        formset = TutorFormSet(self.request.POST, instance=self.object)
        if not formset.is_valid():
            return _con_errores_de_tutores(self, form, formset)
        with transaction.atomic():
            self.object = form.save()
            formset.save()
        messages.success(self.request, "Datos actualizados.")
        return redirect(self.object.get_absolute_url())


def _con_errores_de_tutores(vista, form, formset):
    messages.error(vista.request, "Revisá los datos del tutor: no se guardó nada todavía.")
    contexto = vista.get_context_data(form=form)
    contexto["formset_tutores"] = formset
    return vista.render_to_response(contexto)


@login_required
def inscribir(request, pk):
    """Agrega una inscripción a una categoría de la temporada en curso."""
    jugador = get_object_or_404(Alumno, pk=pk)
    if not request.user.edita_padron:
        messages.error(request, "Solo la subcomisión puede inscribir.")
        return redirect(jugador.get_absolute_url())

    if request.method == "POST":
        form = InscripcionForm(request.POST)
        if form.is_valid():
            inscripcion = form.save(commit=False)
            inscripcion.alumno = jugador
            if Inscripcion.objects.filter(
                alumno=jugador, categoria=inscripcion.categoria
            ).exists():
                messages.warning(request, "Ya estaba inscripto en esa categoría.")
            else:
                inscripcion.save()
                messages.success(request, f"Inscripto en {inscripcion.categoria}.")
        else:
            messages.error(request, "Revisá los datos de la inscripción.")
    return redirect(jugador.get_absolute_url())


@login_required
def dar_de_baja(request, pk):
    """Baja lógica. Nunca se borra un jugador: se pierde todo el historial."""
    jugador = get_object_or_404(Alumno, pk=pk)
    if not request.user.edita_padron:
        messages.error(request, "Solo la subcomisión puede dar de baja.")
        return redirect(jugador.get_absolute_url())

    if request.method == "POST":
        jugador.estado = Alumno.Estado.BAJA
        jugador.fecha_baja = timezone.localdate()
        jugador.motivo_baja = request.POST.get("motivo_baja", "")
        jugador.save()
        jugador.inscripciones.filter(activa=True).update(
            activa=False, fecha_baja=timezone.localdate()
        )
        messages.info(request, f"{jugador} pasó a estado de baja.")
    return redirect(jugador.get_absolute_url())


@login_required
@require_POST
def reactivar(request, pk):
    jugador = get_object_or_404(Alumno, pk=pk)
    if not request.user.edita_padron:
        messages.error(request, "Solo la subcomisión puede reactivar.")
        return redirect(jugador.get_absolute_url())
    jugador.estado = Alumno.Estado.ACTIVO
    jugador.fecha_baja = None
    jugador.motivo_baja = ""
    jugador.save()
    messages.success(request, f"{jugador} está activo de nuevo.")
    return redirect(jugador.get_absolute_url())


@login_required
def importar(request):
    if not request.user.edita_padron:
        messages.error(request, "Solo la subcomisión puede importar el padrón.")
        return redirect("core:tablero")

    resumen = None
    if request.method == "POST":
        form = ImportarCSVForm(request.POST, request.FILES)
        if form.is_valid():
            resumen = procesar_csv(
                form.cleaned_data["archivo"],
                categoria_por_defecto=form.cleaned_data.get("categoria_por_defecto"),
                simular=form.cleaned_data.get("simular", True),
            )
            if resumen["simulado"]:
                messages.info(
                    request,
                    "Simulación terminada. Nada se guardó todavía: revisá el resultado "
                    "y volvé a subir el archivo destildando la simulación.",
                )
            else:
                messages.success(
                    request,
                    f"Importación lista: {len(resumen['creados'])} jugadores nuevos, "
                    f"{len(resumen['actualizados'])} actualizados.",
                )
    else:
        form = ImportarCSVForm()

    return render(request, "padron/importar.html", {"form": form, "resumen": resumen})


@login_required
def plantilla_csv(request):
    """Descarga un CSV de ejemplo con las columnas correctas."""
    respuesta = HttpResponse(content_type="text/csv; charset=utf-8")
    respuesta["Content-Disposition"] = 'attachment; filename="padron-modelo.csv"'
    respuesta.write("\ufeff")

    escritor = csv.writer(respuesta)
    escritor.writerow(
        [
            "apellido",
            "nombre",
            "dni",
            "fecha_nacimiento",
            "telefono",
            "email",
            "direccion",
            "localidad",
            "categoria",
            "tutor_nombre",
            "tutor_telefono",
            "tutor_vinculo",
        ]
    )
    escritor.writerow(
        [
            "Pérez",
            "Martina",
            "48123456",
            "12/03/2010",
            "2475123456",
            "",
            "Belgrano 123",
            "Rojas",
            "Sub-15",
            "Ana Pérez",
            "2475987654",
            "madre",
        ]
    )
    return respuesta


@login_required
def exportar_padron(request):
    """
    Exportar a Excel es barato y rinde: la subcomisión se renueva cada dos
    años y la próxima gente va a querer sacar sus planillas sin depender
    de nadie.

    Sale el padrón entero con DNI y teléfonos de menores: solo subcomisión.
    """
    if not request.user.puede_editar("padron"):
        messages.error(request, "Exportar el padrón completo pide permiso de editar el Padrón.")
        return redirect("padron:lista")
    respuesta = HttpResponse(content_type="text/csv; charset=utf-8")
    fecha = timezone.localdate().strftime("%Y-%m-%d")
    respuesta["Content-Disposition"] = f'attachment; filename="padron-{fecha}.csv"'
    respuesta.write("\ufeff")

    escritor = csv.writer(respuesta)
    escritor.writerow(
        [
            "Apellido",
            "Nombre",
            "DNI",
            "Nacimiento",
            "Edad",
            "Categorías",
            "Teléfono",
            "Tutor",
            "Tel. tutor",
            "Apto médico",
            "Vence",
            "Estado",
        ]
    )

    for a in Alumno.objects.prefetch_related("fichas_medicas", "tutores", "inscripciones__categoria"):
        ficha = a.ficha_medica_actual
        tutor = a.tutor_principal
        escritor.writerow(
            [
                a.apellido,
                a.nombre,
                a.dni,
                a.fecha_nacimiento.strftime("%d/%m/%Y"),
                a.edad,
                a.categorias_texto(),
                a.telefono,
                f"{tutor.nombre} {tutor.apellido}" if tutor else "",
                tutor.telefono if tutor else "",
                ficha.estado_texto if ficha else "Sin ficha",
                ficha.fecha_vencimiento.strftime("%d/%m/%Y") if ficha else "",
                a.get_estado_display(),
            ]
        )
    return respuesta
