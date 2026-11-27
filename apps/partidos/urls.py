from django.urls import path

from . import views

app_name = "partidos"

urlpatterns = [
    path("", views.EquipoListView.as_view(), name="liga"),
    path("equipos/nuevo/", views.equipo_nuevo, name="equipo_nuevo"),
    path("equipos/<int:pk>/", views.equipo, name="equipo"),
    path("equipos/<int:pk>/plantel/", views.plantel, name="plantel"),
    path("equipos/<int:pk>/partido/", views.partido_nuevo, name="partido_nuevo"),
    path("partido/<int:pk>/borrar/", views.partido_borrar, name="partido_borrar"),
    path("partidos/", views.lista, name="lista"),
]
