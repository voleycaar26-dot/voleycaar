import csv

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from apps.core.models import Categoria, Temporada
from apps.usuarios.mixins import SoloSubcomisionMixin

from .forms import AlumnoForm, ImportarCSVForm, InscripcionForm, TutorFormSet
from .importador import procesar_csv
from .models import Alumno, Inscripcion


class AlumnoListView(LoginRequiredMixin, ListView):
    model = Alumno
    template_name = "padron/lista.html"
    context_object_name = "alumnas"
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
        if medico:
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
    context_object_name = "alumna"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        alumna = self.object
        ctx["ficha"] = alumna.ficha_medica_actual
        ctx["historial_fichas"] = alumna.fichas_medicas.all()[:5]
        ctx["inscripciones"] = alumna.inscripciones.select_related(
            "categoria", "categoria__temporada"
        ).order_by("-categoria__temporada__anio")
        ctx["form_inscripcion"] = InscripcionForm()
        return ctx


class AlumnoCreateView(SoloSubcomisionMixin, CreateView):
    model = Alumno
    form_class = AlumnoForm
    template_name = "padron/form.html"
    extra_context = {"titulo": "Nueva alumna"}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["formset_tutores"] = (
            TutorFormSet(self.request.POST) if self.request.POST else TutorFormSet()
        )
        return ctx

    def form_valid(self, form):
        contexto = self.get_context_data()
        formset = contexto["formset_tutores"]
        self.object = form.save()
        if formset.is_valid():
            formset.instance = self.object
            formset.save()
        messages.success(self.request, f"{self.object} quedó cargada en el padrón.")
        return redirect(self.object.get_absolute_url())


class AlumnoUpdateView(SoloSubcomisionMixin, UpdateView):
    model = Alumno
    form_class = AlumnoForm
    template_name = "padron/form.html"
    extra_context = {"titulo": "Editar alumna"}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["formset_tutores"] = (
            TutorFormSet(self.request.POST, instance=self.object)
            if self.request.POST
            else TutorFormSet(instance=self.object)
        )
        return ctx

    def form_valid(self, form):
        contexto = self.get_context_data()
        formset = contexto["formset_tutores"]
        self.object = form.save()
        if formset.is_valid():
            formset.save()
        messages.success(self.request, "Datos actualizados.")
        return redirect(self.object.get_absolute_url())


def inscribir(request, pk):
    """Agrega una inscripción a una categoría de la temporada en curso."""
    alumna = get_object_or_404(Alumno, pk=pk)
    if not request.user.edita_padron:
        messages.error(request, "Solo la subcomisión puede inscribir.")
        return redirect(alumna.get_absolute_url())

    if request.method == "POST":
        form = InscripcionForm(request.POST)
        if form.is_valid():
            inscripcion = form.save(commit=False)
            inscripcion.alumno = alumna
            if Inscripcion.objects.filter(
                alumno=alumna, categoria=inscripcion.categoria
            ).exists():
                messages.warning(request, "Ya estaba inscripta en esa categoría.")
            else:
                inscripcion.save()
                messages.success(request, f"Inscripta en {inscripcion.categoria}.")
        else:
            messages.error(request, "Revisá los datos de la inscripción.")
    return redirect(alumna.get_absolute_url())


def dar_de_baja(request, pk):
    """Baja lógica. Nunca se borra una alumna: se pierde todo el historial."""
    alumna = get_object_or_404(Alumno, pk=pk)
    if not request.user.edita_padron:
        messages.error(request, "Solo la subcomisión puede dar de baja.")
        return redirect(alumna.get_absolute_url())

    if request.method == "POST":
        alumna.estado = Alumno.Estado.BAJA
        alumna.fecha_baja = timezone.localdate()
        alumna.motivo_baja = request.POST.get("motivo_baja", "")
        alumna.save()
        alumna.inscripciones.filter(activa=True).update(
            activa=False, fecha_baja=timezone.localdate()
        )
        messages.info(request, f"{alumna} pasó a estado de baja.")
    return redirect(alumna.get_absolute_url())


def reactivar(request, pk):
    alumna = get_object_or_404(Alumno, pk=pk)
    if not request.user.edita_padron:
        messages.error(request, "Solo la subcomisión puede reactivar.")
        return redirect(alumna.get_absolute_url())
    alumna.estado = Alumno.Estado.ACTIVO
    alumna.fecha_baja = None
    alumna.motivo_baja = ""
    alumna.save()
    messages.success(request, f"{alumna} está activa de nuevo.")
    return redirect(alumna.get_absolute_url())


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
                    f"Importación lista: {len(resumen['creadas'])} alumnas nuevas, "
                    f"{len(resumen['actualizadas'])} actualizadas.",
                )
    else:
        form = ImportarCSVForm()

    return render(request, "padron/importar.html", {"form": form, "resumen": resumen})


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


def exportar_padron(request):
    """
    Exportar a Excel es barato y rinde: la subcomisión se renueva cada dos
    años y la próxima gente va a querer sacar sus planillas sin depender
    de nadie.
    """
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
