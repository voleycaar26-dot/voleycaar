from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count, Q
from django.urls import reverse_lazy
from django.views.generic import (
    CreateView,
    DetailView,
    ListView,
    TemplateView,
    UpdateView,
)

from apps.agenda.models import Recordatorio
from apps.medico.models import FichaMedica
from apps.padron.models import Alumno, Inscripcion
from apps.usuarios.mixins import con_permiso

from .models import Categoria, Temporada, Vencimiento


class TableroView(LoginRequiredMixin, TemplateView):
    """
    Lo primero que se ve al entrar. Muestra lo que hay que resolver hoy,
    no estadísticas lindas.
    """

    template_name = "core/tablero.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        usuario = self.request.user
        temporada = Temporada.vigente()

        if usuario.es_profesor:
            categorias = Categoria.objects.filter(
                profesor=usuario, temporada=temporada, activa=True
            )
            jugadores = Alumno.objects.filter(
                inscripciones__categoria__in=categorias,
                inscripciones__activa=True,
                estado=Alumno.Estado.ACTIVO,
            ).distinct()
        else:
            categorias = Categoria.objects.filter(temporada=temporada, activa=True)
            jugadores = Alumno.objects.filter(estado=Alumno.Estado.ACTIVO)

        jugadores = jugadores.prefetch_related("fichas_medicas")

        sin_ficha, vencidas, por_vencer, en_regla = [], [], [], []
        for jugador in jugadores:
            estado = jugador.estado_medico
            if estado == "sin_ficha":
                sin_ficha.append(jugador)
            elif estado in ("vencida", "no_apta"):
                vencidas.append(jugador)
            elif estado == "por_vencer":
                por_vencer.append(jugador)
            else:
                en_regla.append(jugador)

        # Las barritas de las métricas son proporción sobre el total; con el
        # padrón vacío quedan en cero en vez de romper por división.
        total = len(jugadores)

        def proporcion(cantidad):
            return round(cantidad * 100 / total) if total else 0

        ctx.update(
            {
                "temporada": temporada,
                "categorias": categorias.select_related("profesor").prefetch_related(
                    "horarios"
                ).order_by("orden", "nombre"),
                "total_jugadores": total,
                "pct_habilitados": proporcion(len(en_regla)),
                "pct_por_vencer": proporcion(len(por_vencer)),
                "pct_no_habilitados": proporcion(len(sin_ficha) + len(vencidas)),
                "sin_ficha": sin_ficha,
                "vencidas": vencidas,
                "por_vencer": por_vencer,
                "en_regla_cantidad": len(en_regla),
                "habilitados_para_competir": len(en_regla),
                "no_habilitados": len(sin_ficha) + len(vencidas),
                "vencimientos": Vencimiento.objects.filter(resuelto=False).order_by(
                    "fecha_vencimiento"
                )[:8],
                # Los pendientes van al tablero; los hechos quedan en su pantalla.
                "recordatorios": Recordatorio.objects.filter(hecho=False)[:8],
                "recordatorios_pendientes": Recordatorio.objects.filter(hecho=False).count(),
                "puede_recordar": usuario.puede_editar("calendario") or usuario.es_profesor,
            }
        )
        # Lo que cargan los jugadores desde el portal y espera a alguien.
        from .avisos import aptos_pendientes, pagos_sin_revisar

        if usuario.puede_editar("medico"):
            ctx["aptos_enviados"] = list(aptos_pendientes())
        if usuario.ve_datos_economicos:
            ctx["pagos_portal"] = list(pagos_sin_revisar())
        return ctx


class TemporadaListView(con_permiso("temporadas", "ver"), ListView):
    model = Temporada
    template_name = "core/temporadas.html"
    context_object_name = "temporadas"

    def get_queryset(self):
        # El fixture del año se cuenta acá para entrar a los partidos desde la
        # temporada, que es como está organizado el calendario.
        return super().get_queryset().annotate(
            cantidad_partidos=Count("categorias__equipos__partidos", distinct=True)
        )


class TemporadaCreateView(con_permiso("temporadas"), CreateView):
    model = Temporada
    template_name = "core/form.html"
    fields = ["nombre", "anio", "fecha_inicio", "fecha_fin", "activa", "observaciones"]
    success_url = reverse_lazy("core:temporadas")
    extra_context = {"titulo": "Nueva temporada"}


class TemporadaUpdateView(con_permiso("temporadas"), UpdateView):
    model = Temporada
    template_name = "core/form.html"
    fields = ["nombre", "anio", "fecha_inicio", "fecha_fin", "activa", "cerrada", "observaciones"]
    success_url = reverse_lazy("core:temporadas")
    extra_context = {"titulo": "Editar temporada"}


class CategoriaListView(LoginRequiredMixin, ListView):
    model = Categoria
    template_name = "core/categorias.html"
    context_object_name = "categorias"

    def get_queryset(self):
        qs = Categoria.objects.select_related("temporada", "profesor").prefetch_related("horarios")
        temporada = Temporada.vigente()
        if temporada:
            qs = qs.filter(temporada=temporada)
        if self.request.user.es_profesor:
            qs = qs.filter(profesor=self.request.user)
        return qs.order_by("orden", "nombre")


class CategoriaDetailView(LoginRequiredMixin, DetailView):
    """
    La categoría como plantel, no como fila de configuración.

    Es la pantalla del profesor: entra acá, ve a sus jugadores con nombre y
    apellido, y toma asistencia desde el mismo lugar. Antes había que saltar
    entre Categorías y Asistencia para hacer una sola cosa.
    """

    model = Categoria
    template_name = "core/categoria.html"
    context_object_name = "categoria"

    def get_queryset(self):
        qs = Categoria.objects.select_related("temporada", "profesor").prefetch_related(
            "horarios"
        )
        # El profesor entra solo a las suyas, también por URL.
        if self.request.user.es_profesor:
            qs = qs.filter(profesor=self.request.user)
        return qs

    def get_context_data(self, **kwargs):
        from apps.asistencia.models import Asistencia
        from apps.asistencia.views import puede_tomar

        ctx = super().get_context_data(**kwargs)
        categoria = self.object

        ctx["inscripciones"] = (
            categoria.inscripciones.filter(activa=True)
            .select_related("alumno")
            .prefetch_related("alumno__fichas_medicas")
            .order_by("alumno__apellido", "alumno__nombre")
        )
        ctx["puede_tomar"] = puede_tomar(self.request.user, categoria)
        ctx["ultimos"] = (
            Asistencia.objects.filter(inscripcion__categoria=categoria)
            .values("fecha")
            .annotate(
                presentes=Count("id", filter=Q(estado=Asistencia.Estado.PRESENTE)),
                total=Count("id"),
            )
            .order_by("-fecha")[:5]
        )
        return ctx


class CategoriaCreateView(con_permiso("categorias"), CreateView):
    model = Categoria
    template_name = "core/form.html"
    fields = [
        "temporada",
        "nombre",
        "orden",
        "edad_min",
        "edad_max",
        "profesor",
        "arancel_mensual",
        "activa",
    ]
    success_url = reverse_lazy("core:categorias")
    extra_context = {"titulo": "Nueva categoría"}


class CategoriaUpdateView(con_permiso("categorias"), UpdateView):
    model = Categoria
    template_name = "core/form.html"
    fields = [
        "temporada",
        "nombre",
        "orden",
        "edad_min",
        "edad_max",
        "profesor",
        "arancel_mensual",
        "activa",
    ]
    success_url = reverse_lazy("core:categorias")
    extra_context = {"titulo": "Editar categoría"}


class VencimientoListView(con_permiso("institucional", "ver"), ListView):
    model = Vencimiento
    template_name = "core/vencimientos.html"
    context_object_name = "vencimientos"


class SeguroListView(con_permiso("institucional", "ver"), ListView):
    """
    Los seguros, en su propia pantalla.

    No es un modelo nuevo: un seguro ya es un `Vencimiento` de tipo seguro, y
    duplicarlo daría dos fechas de vencimiento para la misma póliza. Lo que
    cambia es el acceso: la actividad con menores y el seguro caído no es un
    tema más de la lista institucional, y merece una entrada propia en el menú.
    """

    model = Vencimiento
    template_name = "core/seguros.html"
    context_object_name = "vencimientos"

    def get_queryset(self):
        return Vencimiento.objects.filter(tipo=Vencimiento.Tipo.SEGURO).order_by(
            "resuelto", "fecha_vencimiento"
        )


class VencimientoCreateView(con_permiso("institucional"), CreateView):
    model = Vencimiento
    template_name = "core/form.html"
    fields = [
        "tipo",
        "descripcion",
        "entidad",
        "responsable",
        "fecha_vencimiento",
        "archivo",
        "notas",
    ]
    success_url = reverse_lazy("core:vencimientos")
    extra_context = {"titulo": "Nuevo vencimiento"}


class VencimientoUpdateView(con_permiso("institucional"), UpdateView):
    model = Vencimiento
    template_name = "core/form.html"
    fields = [
        "tipo",
        "descripcion",
        "entidad",
        "responsable",
        "fecha_vencimiento",
        "archivo",
        "notas",
        "resuelto",
    ]
    success_url = reverse_lazy("core:vencimientos")
    extra_context = {"titulo": "Editar vencimiento"}


class AvisosView(LoginRequiredMixin, TemplateView):
    """Todo lo que hay que resolver, con un botón para ir a cada cosa."""

    template_name = "core/avisos.html"

    def get_context_data(self, **kwargs):
        from .avisos import avisos

        ctx = super().get_context_data(**kwargs)
        ctx["avisos"] = avisos(self.request.user)
        return ctx
