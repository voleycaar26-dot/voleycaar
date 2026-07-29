from django.urls import path

from . import views

app_name = "padron"

urlpatterns = [
    path("", views.AlumnoListView.as_view(), name="lista"),
    path("nueva/", views.AlumnoCreateView.as_view(), name="nueva"),
    path("importar/", views.importar, name="importar"),
    path("importar/modelo.csv", views.plantilla_csv, name="plantilla_csv"),
    path("exportar/", views.exportar_padron, name="exportar"),
    path("<int:pk>/", views.AlumnoDetailView.as_view(), name="detalle"),
    path("<int:pk>/editar/", views.AlumnoUpdateView.as_view(), name="editar"),
    path("<int:pk>/inscribir/", views.inscribir, name="inscribir"),
    path("<int:pk>/baja/", views.dar_de_baja, name="baja"),
    path("<int:pk>/reactivar/", views.reactivar, name="reactivar"),
]
