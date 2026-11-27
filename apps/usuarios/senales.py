"""Ingresos, salidas e intentos fallidos al registro de actividad."""

from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from .middleware import ip_de


def _anotar(request, usuario, tipo, accion, quien=None):
    from .models import Actividad

    Actividad.objects.create(
        usuario=usuario if usuario and usuario.pk else None,
        quien=(quien or (usuario.get_username() if usuario else ""))[:150] or "(desconocido)",
        tipo=tipo, accion=accion, ip=ip_de(request) if request else None,
        ruta=(request.path[:250] if request else ""),
    )


@receiver(user_logged_in)
def entro(sender, request, user, **kwargs):
    _anotar(request, user, "ingreso", "Entró al sistema")


@receiver(user_logged_out)
def salio(sender, request, user, **kwargs):
    if user:
        _anotar(request, user, "salida", "Salió del sistema")


@receiver(user_login_failed)
def fallo(sender, credentials, request=None, **kwargs):
    from .models import Usuario

    nombre = (credentials or {}).get("username", "")
    usuario = Usuario.objects.filter(username=nombre).first() if nombre else None
    _anotar(request, usuario, "fallido", "Intento de ingreso con contraseña equivocada", quien=nombre)
