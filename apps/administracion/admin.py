from django.contrib import admin

from .models import Movimiento


@admin.register(Movimiento)
class MovimientoAdmin(admin.ModelAdmin):
    list_display = ("fecha", "tipo", "rubro", "descripcion", "monto", "medio")
    list_filter = ("tipo", "rubro", "medio", "fecha")
    search_fields = ("descripcion", "entidad", "comprobante")
    date_hierarchy = "fecha"
