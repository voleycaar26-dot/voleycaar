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


class SoloSubcomisionMixin(LoginRequiredMixin, MensajeSinPermisoMixin):
    mensaje_sin_permiso = "Esa sección es solo para la subcomisión."

    def test_func(self):
        return self.request.user.es_subcomision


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
