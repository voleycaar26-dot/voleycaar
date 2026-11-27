from django.contrib import admin

from .models import Categoria, Horario, Temporada, Vencimiento


class HorarioInline(admin.TabularInline):
    model = Horario
    extra = 1


class CategoriaInline(admin.TabularInline):
    model = Categoria
    extra = 0
    fields = ("nombre", "orden", "edad_min", "edad_max", "profesor", "arancel_mensual", "activa")


@admin.register(Temporada)
class TemporadaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "anio", "fecha_inicio", "fecha_fin", "activa", "cerrada")
    list_filter = ("activa", "cerrada")
    inlines = [CategoriaInline]


@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "temporada", "profesor", "cantidad_inscriptos", "arancel_mensual", "activa")
    list_filter = ("temporada", "activa")
    search_fields = ("nombre",)
    inlines = [HorarioInline]


@admin.register(Vencimiento)
class VencimientoAdmin(admin.ModelAdmin):
    list_display = ("descripcion", "tipo", "fecha_vencimiento", "responsable", "estado", "resuelto")
    list_filter = ("tipo", "resuelto")
    search_fields = ("descripcion", "entidad")
