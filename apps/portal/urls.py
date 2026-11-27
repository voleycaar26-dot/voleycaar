from django.urls import path

from . import views

app_name = "portal"

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("crear-cuenta/", views.registro, name="registro"),
    path("pagar/", views.subir_pago, name="subir_pago"),
    path("apto/", views.subir_apto, name="subir_apto"),
    path("correo/", views.correo, name="correo"),
    path("recibo/<int:pk>.pdf", views.recibo, name="recibo"),
    path("libre-deuda.pdf", views.libre_deuda, name="libre_deuda"),
    path("desvincular/<int:alumno_pk>/", views.desvincular, name="desvincular"),
    path("vista-previa/<int:alumno_pk>/", views.vista_previa, name="vista_previa"),
]
