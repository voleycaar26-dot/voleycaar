"""
Recuperar la contraseña por correo.

Es el circuito de Django (link firmado de un solo uso que vence en 2 horas),
con tres ajustes propios:

- El link se arma con la dirección desde la que entró la persona. El sitio de
  Django quedó como "example.com" y los links habrían salido rotos.
- Se limitan los pedidos por IP: si no, la pantalla serviría para llenarle de
  mails la casilla a cualquiera.
- La respuesta es siempre la misma, exista o no el correo: no se puede usar
  para averiguar quién tiene cuenta.

Sirve para quien entra con contraseña (jugadores, y comisión si la usa). Las
cuentas que entran solo con Google no tienen contraseña y no reciben nada.
"""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm
from django.core.cache import cache
from django.shortcuts import redirect
from django.urls import reverse_lazy

PEDIDOS_POR_HORA = 5


def _ip(request):
    reenviada = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return reenviada.split(",")[0].strip() or request.META.get("REMOTE_ADDR", "")


class RecuperarForm(PasswordResetForm):
    def save(self, *args, request=None, **kwargs):
        # La dirección real (no "example.com"), y https si se entró por https.
        kwargs["domain_override"] = request.get_host()
        kwargs["use_https"] = request.is_secure()
        return super().save(*args, request=request, **kwargs)


class ClaveNuevaForm(SetPasswordForm):
    """Mismas reglas de contraseña que al crear la cuenta."""


class PedirView(auth_views.PasswordResetView):
    form_class = RecuperarForm
    template_name = "recuperar/pedir.html"
    email_template_name = "recuperar/mail.txt"
    subject_template_name = "recuperar/asunto.txt"
    success_url = reverse_lazy("usuarios:recuperar_enviado")
    extra_email_context = {"CLUB": settings.CLUB}

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("/")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["sin_correo"] = not settings.CORREO_CONFIGURADO and not settings.DEBUG
        return ctx

    def form_valid(self, form):
        if not settings.CORREO_CONFIGURADO and not settings.DEBUG:
            messages.error(self.request, "El envío de correos todavía no está configurado. Pedile a la subcomisión.")
            return redirect("usuarios:recuperar")
        clave = f"recuperar-pedidos:{_ip(self.request)}"
        pedidos = cache.get(clave, 0)
        if pedidos >= PEDIDOS_POR_HORA:
            messages.error(self.request, "Pediste demasiados correos. Esperá una hora y probá de nuevo.")
            return redirect("usuarios:recuperar")
        cache.set(clave, pedidos + 1, 60 * 60)
        return super().form_valid(form)


class EnviadoView(auth_views.PasswordResetDoneView):
    template_name = "recuperar/enviado.html"


class ElegirView(auth_views.PasswordResetConfirmView):
    form_class = ClaveNuevaForm
    template_name = "recuperar/elegir.html"
    success_url = reverse_lazy("usuarios:recuperar_listo")


class ListoView(auth_views.PasswordResetCompleteView):
    template_name = "recuperar/listo.html"
