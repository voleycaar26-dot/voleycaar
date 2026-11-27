from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q, Sum
from django.urls import reverse_lazy
from django.views.generic import CreateView, ListView, UpdateView

from apps.usuarios.mixins import SoloSubcomisionMixin

from .models import Articulo


class ArticuloListView(LoginRequiredMixin, ListView):
    """
    El inventario. Lo mira cualquiera del club —el profe necesita saber con
    cuántas pelotas cuenta— pero solo la subcomisión lo edita.
    """

    model = Articulo
    template_name = "utileria/lista.html"
    context_object_name = "articulos"

    def get_queryset(self):
        qs = Articulo.objects.select_related("categoria")

        buscado = self.request.GET.get("q", "").strip()
        if buscado:
            qs = qs.filter(
                Q(nombre__icontains=buscado)
                | Q(ubicacion__icontains=buscado)
                | Q(observaciones__icontains=buscado)
            )

        tipo = self.request.GET.get("tipo", "")
        if tipo:
            qs = qs.filter(tipo=tipo)

        # Lo dado de baja se esconde salvo que se pida a propósito: el
        # inventario de todos los días es el de lo que se puede usar.
        if self.request.GET.get("bajas") != "1":
            qs = qs.exclude(estado=Articulo.Estado.BAJA)

        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        en_uso = Articulo.objects.exclude(estado=Articulo.Estado.BAJA)

        resumen = []
        for valor, etiqueta in Articulo.Tipo.choices:
            total = en_uso.filter(tipo=valor).aggregate(n=Sum("cantidad"))["n"] or 0
            if total:
                resumen.append({"etiqueta": etiqueta, "total": total, "tipo": valor})

        ctx.update(
            {
                "resumen": resumen,
                "total_unidades": en_uso.aggregate(n=Sum("cantidad"))["n"] or 0,
                "a_revisar": en_uso.filter(
                    estado__in=[Articulo.Estado.REPARAR, Articulo.Estado.REGULAR]
                ).order_by("estado"),
                "cantidad_bajas": Articulo.objects.filter(
                    estado=Articulo.Estado.BAJA
                ).count(),
                "tipos": Articulo.Tipo.choices,
                "filtro_tipo": self.request.GET.get("tipo", ""),
                "buscado": self.request.GET.get("q", ""),
                "ver_bajas": self.request.GET.get("bajas") == "1",
            }
        )
        return ctx


CAMPOS = [
    "nombre",
    "tipo",
    "cantidad",
    "estado",
    "ubicacion",
    "categoria",
    "fecha_alta",
    "observaciones",
]


class ArticuloCreateView(SoloSubcomisionMixin, CreateView):
    model = Articulo
    template_name = "core/form.html"
    fields = CAMPOS
    success_url = reverse_lazy("utileria:lista")
    extra_context = {"titulo": "Nuevo artículo"}


class ArticuloUpdateView(SoloSubcomisionMixin, UpdateView):
    model = Articulo
    template_name = "core/form.html"
    fields = CAMPOS
    success_url = reverse_lazy("utileria:lista")
    extra_context = {"titulo": "Editar artículo"}
