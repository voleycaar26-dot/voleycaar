from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("apps.core.urls")),
    path("padron/", include("apps.padron.urls")),
    path("medico/", include("apps.medico.urls")),
    path("", include("apps.usuarios.urls")),
    path("accounts/", include("allauth.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

admin.site.site_header = "CAAR Vóley · Administración"
admin.site.site_title = "CAAR Vóley"
admin.site.index_title = "Gestión de la actividad"
