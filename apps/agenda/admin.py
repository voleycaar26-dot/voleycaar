from django.contrib import admin

from .models import Evento


@admin.register(Evento)
class EventoAdmin(admin.ModelAdmin):
    list_display = ("fecha", "titulo", "tipo", "categoria", "lugar")
    list_filter = ("tipo", "categoria", "fecha")
    search_fields = ("titulo", "lugar", "descripcion")
    date_hierarchy = "fecha"
