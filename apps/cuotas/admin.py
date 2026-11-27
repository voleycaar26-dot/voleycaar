from django.contrib import admin

from .models import Cuota, Pago, Sorteo


class SinBorrarPagos:
    """Los pagos se anulan desde Cobranza, con motivo. Acá tampoco se borran."""

    def has_delete_permission(self, request, obj=None):
        return False


class PagoInline(SinBorrarPagos, admin.TabularInline):
    model = Pago
    extra = 0


@admin.register(Cuota)
class CuotaAdmin(admin.ModelAdmin):
    list_display = ("periodo", "inscripcion", "monto", "vencimiento", "exenta")
    list_filter = ("exenta", "periodo", "inscripcion__categoria")
    search_fields = ("inscripcion__alumno__apellido", "inscripcion__alumno__nombre")
    date_hierarchy = "periodo"
    inlines = [PagoInline]


@admin.register(Pago)
class PagoAdmin(SinBorrarPagos, admin.ModelAdmin):
    list_display = ("fecha", "cuota", "monto", "medio", "registrado_por", "anulado_en")
    list_filter = ("medio", "fecha", ("anulado_en", admin.EmptyFieldListFilter))
    search_fields = ("cuota__inscripcion__alumno__apellido", "comprobante")


@admin.register(Sorteo)
class SorteoAdmin(admin.ModelAdmin):
    """Solo para mirar: el resultado de un sorteo no se edita ni se borra."""

    list_display = ("periodo", "premio_1", "ganador_1", "numero_1", "armado_por")

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False
