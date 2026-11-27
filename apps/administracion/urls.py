from django.urls import path

from . import views

app_name = "administracion"

urlpatterns = [
    path("", views.caja, name="caja"),
    path("nuevo/", views.movimiento, name="nuevo"),
    path("evento/<int:pk>/", views.cuenta_evento, name="evento"),
    path("<int:pk>/", views.movimiento, name="editar"),
    path("<int:pk>/borrar/", views.borrar, name="borrar"),
]
