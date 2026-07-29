from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .forms import UsuarioChangeForm, UsuarioCreationForm
from .models import Usuario


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    add_form = UsuarioCreationForm
    form = UsuarioChangeForm
    model = Usuario

    list_display = ("username", "get_full_name", "email", "rol", "cargo", "habilitado")
    list_filter = ("rol", "habilitado", "is_active", "is_staff")
    search_fields = ("username", "first_name", "last_name", "email", "dni")

    fieldsets = UserAdmin.fieldsets + (
        (
            "Datos de la actividad",
            {"fields": ("rol", "cargo", "telefono", "dni", "habilitado")},
        ),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        (
            "Datos de la actividad",
            {"fields": ("email", "first_name", "last_name", "rol", "cargo", "telefono")},
        ),
    )
