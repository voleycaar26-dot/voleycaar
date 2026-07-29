from django.contrib import admin

from .models import Alumno, Inscripcion, Tutor


class TutorInline(admin.TabularInline):
    model = Tutor
    extra = 1


class InscripcionInline(admin.TabularInline):
    model = Inscripcion
    extra = 0
    autocomplete_fields = []


@admin.register(Alumno)
class AlumnoAdmin(admin.ModelAdmin):
    list_display = ("apellido", "nombre", "dni", "edad", "estado_medico", "estado")
    list_filter = ("estado", "sexo", "localidad", "autoriza_imagen")
    search_fields = ("apellido", "nombre", "dni")
    inlines = [TutorInline, InscripcionInline]
    date_hierarchy = "fecha_alta"


@admin.register(Inscripcion)
class InscripcionAdmin(admin.ModelAdmin):
    list_display = ("alumno", "categoria", "fecha_inscripcion", "activa")
    list_filter = ("activa", "categoria__temporada", "categoria")
    search_fields = ("alumno__apellido", "alumno__nombre", "alumno__dni")
