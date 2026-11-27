from django.urls import path

from . import views

app_name = "utileria"

urlpatterns = [
    path("", views.ArticuloListView.as_view(), name="lista"),
    path("nuevo/", views.ArticuloCreateView.as_view(), name="nuevo"),
    path("<int:pk>/", views.ArticuloUpdateView.as_view(), name="editar"),
]
