"""Mixins de permisos, para no repetir condiciones en cada vista."""

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib import messages
from django.shortcuts import redirect


class MensajeSinPermisoMixin(UserPassesTestMixin):
    mensaje_sin_permiso = "No tenés permiso para entrar a esa sección."

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            messages.error(self.request, self.mensaje_sin_permiso)
            return redirect("core:tablero")
        return super().handle_no_permission()


class DatosEconomicosMixin(LoginRequiredMixin, MensajeSinPermisoMixin):
    mensaje_sin_permiso = "Los datos económicos los maneja la subcomisión."

    def test_func(self):
        return self.request.user.ve_datos_economicos


class DatosClinicosMixin(LoginRequiredMixin, MensajeSinPermisoMixin):
    mensaje_sin_permiso = (
        "Los datos clínicos son información sensible de menores y "
        "solo los ve la subcomisión."
    )

    def test_func(self):
        return self.request.user.ve_datos_clinicos


class PermisoMixin(LoginRequiredMixin, MensajeSinPermisoMixin):
    """
    Para pantallas que piden un permiso de sección: `seccion = "padron"` y
    `nivel = "editar"` (o "ver"). El middleware ya cubre lo básico por
    dirección; esto sirve donde abrir el formulario ya es editar.
    """

    seccion = None
    nivel = "editar"

    def test_func(self):
        u = self.request.user
        return u.puede_editar(self.seccion) if self.nivel == "editar" else u.puede_ver(self.seccion)

    def get_permission_denied_message(self):
        from .permisos import NOMBRE

        return f"No tenés permiso para {'modificar' if self.nivel == 'editar' else 'ver'} {NOMBRE[self.seccion]}."

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            messages.error(self.request, self.get_permission_denied_message())
            return redirect("core:tablero")
        return super().handle_no_permission()


def con_permiso(seccion, nivel="editar"):
    """Crea la clase base para una vista con ese permiso: `con_permiso("padron")`."""
    return type(f"Permiso_{seccion}_{nivel}", (PermisoMixin,), {"seccion": seccion, "nivel": nivel})
