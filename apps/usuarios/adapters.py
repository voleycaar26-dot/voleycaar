"""
Registro cerrado.

Este es el punto que más se pasa por alto: si dejás el signup abierto,
*cualquier persona con una cuenta de Google puede entrar al sistema*.
Acá se corta de dos maneras:

1. Nadie puede auto-registrarse (ni por formulario ni por Google).
2. Google solo deja entrar si ese mail ya fue dado de alta por la
   subcomisión y está habilitado.
"""

from allauth.account.adapter import DefaultAccountAdapter
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.contrib import messages
from django.core.exceptions import PermissionDenied

from .models import Usuario


class AdapterCuentaCerrada(DefaultAccountAdapter):
    def is_open_for_signup(self, request):
        return False


class AdapterGoogleCerrado(DefaultSocialAccountAdapter):
    def is_open_for_signup(self, request, sociallogin):
        return False

    def pre_social_login(self, request, sociallogin):
        """Vincula el login de Google con el usuario ya dado de alta."""
        if sociallogin.is_existing:
            return

        email = (sociallogin.account.extra_data or {}).get("email", "").lower().strip()
        if not email:
            raise PermissionDenied("Google no devolvió un correo.")

        # Solo cuentas de la comisión. Las del portal entran con DNI y
        # contraseña: su correo lo escribe la familia al registrarse y nadie
        # verifica que sea suyo, así que no puede abrir una sesión con Google.
        usuario = Usuario.objects.filter(email__iexact=email).exclude(rol="jugador").first()

        if usuario is None:
            messages.error(
                request,
                f"El correo {email} no está dado de alta. Pedile a la subcomisión "
                f"que te cree el usuario.",
            )
            raise PermissionDenied("Correo no habilitado.")

        if not usuario.habilitado or not usuario.is_active:
            messages.error(request, "Tu usuario está deshabilitado.")
            raise PermissionDenied("Usuario deshabilitado.")

        sociallogin.connect(request, usuario)
