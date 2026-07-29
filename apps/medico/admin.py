from django.contrib import admin

from .models import FichaMedica


@admin.register(FichaMedica)
class FichaMedicaAdmin(admin.ModelAdmin):
    list_display = ("alumno", "fecha_emision", "fecha_vencimiento", "apto", "estado_texto")
    list_filter = ("apto", "fecha_vencimiento", "grupo_sanguineo")
    search_fields = ("alumno__apellido", "alumno__nombre", "alumno__dni", "profesional")
    date_hierarchy = "fecha_emision"
    readonly_fields = ("cargada_por", "creado", "modificado")
