"""Deja la temporada en curso disponible en cada request."""

from .models import Temporada


class TemporadaActivaMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.temporada = None
        if request.user.is_authenticated:
            try:
                request.temporada = Temporada.vigente()
            except Exception:
                request.temporada = None
        return self.get_response(request)
