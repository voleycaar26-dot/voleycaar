from django.urls import path

from . import views

app_name = "agenda"

urlpatterns = [
    path("", views.calendario, name="calendario"),
    path("nuevo/", views.EventoCreateView.as_view(), name="nuevo"),
    path("<int:pk>/", views.EventoUpdateView.as_view(), name="editar"),
    path("recordatorios/", views.recordatorios, name="recordatorios"),
    path("recordatorios/nuevo/", views.recordatorio_nuevo, name="recordatorio_nuevo"),
    path("recordatorios/<int:pk>/alternar/", views.recordatorio_alternar, name="recordatorio_alternar"),
    path("recordatorios/<int:pk>/borrar/", views.recordatorio_borrar, name="recordatorio_borrar"),
]
