from django.contrib import admin

from .models import Articulo


@admin.register(Articulo)
class ArticuloAdmin(admin.ModelAdmin):
    list_display = ("nombre", "tipo", "cantidad", "estado", "ubicacion", "categoria")
    list_filter = ("tipo", "estado", "categoria")
    search_fields = ("nombre", "ubicacion", "observaciones")
