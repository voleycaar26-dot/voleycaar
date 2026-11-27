from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("apps.core.urls")),
    path("padron/", include("apps.padron.urls")),
    path("medico/", include("apps.medico.urls")),
    path("asistencia/", include("apps.asistencia.urls")),
    path("utileria/", include("apps.utileria.urls")),
    path("liga/", include("apps.partidos.urls")),
    path("calendario/", include("apps.agenda.urls")),
    path("cuotas/", include("apps.cuotas.urls")),
    path("reportes/", include("apps.reportes.urls")),
    path("administracion/", include("apps.administracion.urls")),
    path("portal/", include("apps.portal.urls")),
    path("", include("apps.usuarios.urls")),
    path("accounts/", include("allauth.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

admin.site.site_header = "CAAR Vóley · Administración"
admin.site.site_title = "CAAR Vóley"
admin.site.index_title = "Gestión de la actividad"
