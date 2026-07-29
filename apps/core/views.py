from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse_lazy
from django.views.generic import CreateView, ListView, TemplateView, UpdateView

from apps.medico.models import FichaMedica
from apps.padron.models import Alumno, Inscripcion
from apps.usuarios.mixins import SoloSubcomisionMixin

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
            alumnas = Alumno.objects.filter(
                inscripciones__categoria__in=categorias,
                inscripciones__activa=True,
                estado=Alumno.Estado.ACTIVO,
            ).distinct()
        else:
            categorias = Categoria.objects.filter(temporada=temporada, activa=True)
            alumnas = Alumno.objects.filter(estado=Alumno.Estado.ACTIVO)

        alumnas = alumnas.prefetch_related("fichas_medicas")

        sin_ficha, vencidas, por_vencer, en_regla = [], [], [], []
        for alumna in alumnas:
            estado = alumna.estado_medico
            if estado == "sin_ficha":
                sin_ficha.append(alumna)
            elif estado in ("vencida", "no_apta"):
                vencidas.append(alumna)
            elif estado == "por_vencer":
                por_vencer.append(alumna)
            else:
                en_regla.append(alumna)

        # Las barritas de las métricas son proporción sobre el total; con el
        # padrón vacío quedan en cero en vez de romper por división.
        total = len(alumnas)

        def proporcion(cantidad):
            return round(cantidad * 100 / total) if total else 0

        ctx.update(
            {
                "temporada": temporada,
                "categorias": categorias.select_related("profesor").prefetch_related(
                    "horarios"
                ).order_by("orden", "nombre"),
                "total_alumnas": total,
                "pct_habilitadas": proporcion(len(en_regla)),
                "pct_por_vencer": proporcion(len(por_vencer)),
                "pct_no_habilitadas": proporcion(len(sin_ficha) + len(vencidas)),
                "sin_ficha": sin_ficha,
                "vencidas": vencidas,
                "por_vencer": por_vencer,
                "en_regla_cantidad": len(en_regla),
                "habilitadas_para_competir": len(en_regla),
                "no_habilitadas": len(sin_ficha) + len(vencidas),
                "vencimientos": Vencimiento.objects.filter(resuelto=False).order_by(
                    "fecha_vencimiento"
                )[:8],
            }
        )
        return ctx


class TemporadaListView(SoloSubcomisionMixin, ListView):
    model = Temporada
    template_name = "core/temporadas.html"
    context_object_name = "temporadas"


class TemporadaCreateView(SoloSubcomisionMixin, CreateView):
    model = Temporada
    template_name = "core/form.html"
    fields = ["nombre", "anio", "fecha_inicio", "fecha_fin", "activa", "observaciones"]
    success_url = reverse_lazy("core:temporadas")
    extra_context = {"titulo": "Nueva temporada"}


class TemporadaUpdateView(SoloSubcomisionMixin, UpdateView):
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


class CategoriaCreateView(SoloSubcomisionMixin, CreateView):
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


class CategoriaUpdateView(SoloSubcomisionMixin, UpdateView):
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


class VencimientoListView(SoloSubcomisionMixin, ListView):
    model = Vencimiento
    template_name = "core/vencimientos.html"
    context_object_name = "vencimientos"


class VencimientoCreateView(SoloSubcomisionMixin, CreateView):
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


class VencimientoUpdateView(SoloSubcomisionMixin, UpdateView):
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
