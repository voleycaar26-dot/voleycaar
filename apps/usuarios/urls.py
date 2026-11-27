from django.urls import path

from . import recuperar, views

app_name = "usuarios"

urlpatterns = [
    path("entrar/", views.EntrarView.as_view(), name="entrar"),
    path("salir/", views.SalirView.as_view(), name="salir"),
    path("recuperar/", recuperar.PedirView.as_view(), name="recuperar"),
    path("recuperar/enviado/", recuperar.EnviadoView.as_view(), name="recuperar_enviado"),
    path("recuperar/<uidb64>/<token>/", recuperar.ElegirView.as_view(), name="recuperar_elegir"),
    path("recuperar/listo/", recuperar.ListoView.as_view(), name="recuperar_listo"),
    path("staff/", views.UsuarioListView.as_view(), name="lista"),
    path("staff/nuevo/", views.UsuarioCreateView.as_view(), name="nuevo"),
    path("staff/<int:pk>/editar/", views.UsuarioUpdateView.as_view(), name="editar"),
    path("cambiar-clave/", views.CambiarClaveView.as_view(), name="cambiar_clave"),
    path("actividad/", views.ActividadView.as_view(), name="actividad"),
]
