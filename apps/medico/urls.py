from django.urls import path

from . import views

app_name = "medico"

urlpatterns = [
    path("", views.ControlMedicoListView.as_view(), name="control"),
    path("alumna/<int:alumno_pk>/cargar/", views.cargar_ficha, name="cargar"),
    path("alumna/<int:alumno_pk>/pdf/", views.descargar_ficha, name="pdf"),
    path("alumna/<int:alumno_pk>/en-blanco/", views.ficha_en_blanco, name="en_blanco"),
]
