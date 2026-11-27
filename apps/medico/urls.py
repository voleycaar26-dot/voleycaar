from django.urls import path

from . import views

app_name = "medico"

urlpatterns = [
    path("", views.control, name="control"),
    path("faltantes.pdf", views.aptos_faltantes, name="faltantes"),
    path("certificado/<int:ficha_pk>/", views.ver_certificado, name="certificado"),
    path("apto-enviado/<int:pk>/", views.ver_apto_enviado, name="apto_enviado"),
    path("apto-enviado/<int:pk>/rechazar/", views.rechazar_apto, name="rechazar_apto"),
    path("jugador/<int:alumno_pk>/cargar/", views.cargar_ficha, name="cargar"),
    path("jugador/<int:alumno_pk>/pdf/", views.descargar_ficha, name="pdf"),
    path("jugador/<int:alumno_pk>/en-blanco/", views.ficha_en_blanco, name="en_blanco"),
]
