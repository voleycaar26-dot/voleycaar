from django.urls import path

from . import views

app_name = "asistencia"

urlpatterns = [
    path("", views.elegir, name="elegir"),
    path("<int:categoria_pk>/", views.tomar, name="tomar"),
    path("<int:categoria_pk>/historial/", views.historial, name="historial"),
]
