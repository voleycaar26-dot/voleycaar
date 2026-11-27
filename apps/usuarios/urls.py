from django.urls import path

from . import views

app_name = "usuarios"

urlpatterns = [
    path("entrar/", views.EntrarView.as_view(), name="entrar"),
    path("salir/", views.SalirView.as_view(), name="salir"),
    path("staff/", views.UsuarioListView.as_view(), name="lista"),
    path("staff/nuevo/", views.UsuarioCreateView.as_view(), name="nuevo"),
    path("staff/<int:pk>/editar/", views.UsuarioUpdateView.as_view(), name="editar"),
]
