from django.contrib import admin

from .models import Equipo, IntegranteEquipo, Partido


class IntegranteInline(admin.TabularInline):
    model = IntegranteEquipo
    extra = 0


class PartidoInline(admin.TabularInline):
    model = Partido
    extra = 0


@admin.register(Equipo)
class EquipoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "categoria", "torneo", "activo", "camisetas_sin_devolver")
    list_filter = ("categoria", "activo")
    search_fields = ("nombre", "torneo")
    inlines = [IntegranteInline, PartidoInline]


@admin.register(Partido)
class PartidoAdmin(admin.ModelAdmin):
    list_display = ("fecha", "hora", "equipo", "rival", "condicion", "lugar")
    list_filter = ("equipo__categoria", "condicion", "fecha")
    search_fields = ("rival", "lugar")
    date_hierarchy = "fecha"


@admin.register(IntegranteEquipo)
class IntegranteAdmin(admin.ModelAdmin):
    list_display = ("numero", "inscripcion", "equipo", "devuelta")
    list_filter = ("devuelta", "equipo__categoria")
    search_fields = ("inscripcion__alumno__apellido", "inscripcion__alumno__nombre")
