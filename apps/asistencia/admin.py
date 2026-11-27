from django.contrib import admin

from .models import Asistencia


@admin.register(Asistencia)
class AsistenciaAdmin(admin.ModelAdmin):
    list_display = ("fecha", "inscripcion", "estado", "registrado_por")
    list_filter = ("estado", "fecha", "inscripcion__categoria")
    search_fields = (
        "inscripcion__alumno__apellido",
        "inscripcion__alumno__nombre",
        "inscripcion__alumno__dni",
    )
    date_hierarchy = "fecha"
    autocomplete_fields = ("inscripcion",)
