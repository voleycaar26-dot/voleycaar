from django.urls import path

from . import views

app_name = "usuarios"

urlpatterns = [
    path("entrar/", views.EntrarView.as_view(), name="entrar"),
    path("salir/", views.SalirView.as_view(), name="salir"),
    path("equipo/", views.UsuarioListView.as_view(), name="lista"),
    path("equipo/nuevo/", views.UsuarioCreateView.as_view(), name="nuevo"),
    path("equipo/<int:pk>/editar/", views.UsuarioUpdateView.as_view(), name="editar"),
]
