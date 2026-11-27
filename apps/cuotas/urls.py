from django.urls import path

from . import views

app_name = "cuotas"

urlpatterns = [
    path("", views.CuotaListView.as_view(), name="lista"),
    path("generar/", views.generar, name="generar"),
    path("recordatorios/", views.recordatorios, name="recordatorios"),
    path("sorteos/", views.sorteos, name="sorteos"),
    path("sorteos/armar/", views.armar_sorteo, name="armar_sorteo"),
    path("sorteos/anual/", views.sorteos_anual, name="sorteos_anual"),
    path("sorteos/<int:pk>/", views.sorteo_detalle, name="sorteo"),
    path("sorteos/<int:pk>/sortear/", views.sortear_mes, name="sortear"),
    path("jugador/<int:alumno_pk>/recordar/", views.recordar, name="recordar"),
    path("<int:pk>/pago/", views.registrar_pago, name="pago"),
    path("jugador/<int:alumno_pk>/cobrar/", views.cobrar_varias, name="cobrar_varias"),
    path("pago/<int:pk>/anular/", views.anular_pago, name="anular_pago"),
    path("pago/<int:pk>/revisado/", views.revisar_pago, name="revisar_pago"),
    path("pago/<int:pk>/recibo/", views.recibo_listo, name="recibo_listo"),
    path("pago/<int:pk>/recibo.pdf", views.recibo, name="recibo"),
    path("pago/<int:pk>/comprobante/", views.comprobante, name="comprobante"),
    path("jugador/<int:alumno_pk>/libre-deuda.pdf", views.libre_deuda, name="libre_deuda"),
]
