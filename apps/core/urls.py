from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.TableroView.as_view(), name="tablero"),
    path("avisos/", views.AvisosView.as_view(), name="avisos"),
    path("temporadas/", views.TemporadaListView.as_view(), name="temporadas"),
    path("temporadas/nueva/", views.TemporadaCreateView.as_view(), name="temporada_nueva"),
    path("temporadas/<int:pk>/", views.TemporadaUpdateView.as_view(), name="temporada_editar"),
    path("categorias/", views.CategoriaListView.as_view(), name="categorias"),
    path("categorias/nueva/", views.CategoriaCreateView.as_view(), name="categoria_nueva"),
    path("categorias/<int:pk>/ficha/", views.CategoriaDetailView.as_view(), name="categoria"),
    path("categorias/<int:pk>/", views.CategoriaUpdateView.as_view(), name="categoria_editar"),
    path("institucional/", views.VencimientoListView.as_view(), name="vencimientos"),
    path("seguros/", views.SeguroListView.as_view(), name="seguros"),
    path("institucional/nuevo/", views.VencimientoCreateView.as_view(), name="vencimiento_nuevo"),
    path("institucional/<int:pk>/", views.VencimientoUpdateView.as_view(), name="vencimiento_editar"),
]
