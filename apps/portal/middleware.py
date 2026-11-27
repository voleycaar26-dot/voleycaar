"""
Una cuenta de jugador entra al portal y a nada más.

Es un control central a propósito: la app tiene decenas de pantallas que
solo piden "estar logueado" (el tablero, el padrón, la liga…). En vez de
acordarse de excluir al jugador en cada una, acá se lo manda al portal
siempre. Si mañana se agrega una pantalla nueva, ya queda protegida.
"""

from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect

PERMITIDAS = ("/portal/", "/salir/", "/static/", "/accounts/logout/")


class SoloPortalMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        usuario = request.user
        if usuario.is_authenticated and getattr(usuario, "es_jugador", False):
            if not usuario.habilitado or not usuario.jugador_id:
                logout(request)
                messages.error(request, "Tu cuenta del portal ya no está activa. Consultá a la subcomisión.")
                return redirect("usuarios:entrar")
            if not request.path.startswith(PERMITIDAS):
                return redirect("portal:inicio")
        return self.get_response(request)
