from django.conf import settings

from .models import Vencimiento

# Prefijo de URL → sección que se marca activa en la barra lateral.
SECCIONES = [
    ("/padron/", "padron"),
    ("/medico/", "medico"),
    ("/categorias/", "categorias"),
    ("/institucional/", "institucional"),
    ("/temporadas/", "temporadas"),
    ("/equipo/", "equipo"),
]


def _seccion(path):
    for prefijo, nombre in SECCIONES:
        if path.startswith(prefijo):
            return nombre
    return "tablero" if path == "/" else ""


def contexto_club(request):
    ctx = {
        "CLUB": settings.CLUB,
        "temporada_actual": getattr(request, "temporada", None),
        "seccion": _seccion(request.path),
    }

    # La campana cuenta lo institucional pendiente. Lo médico queda afuera: para
    # saber el estado de una alumna hay que recorrer sus fichas, y eso no se
    # paga en cada request de cada pantalla.
    if request.user.is_authenticated and getattr(request.user, "es_subcomision", False):
        vencimientos = Vencimiento.objects.filter(resuelto=False).only(
            "fecha_vencimiento", "resuelto"
        )
        ctx["pendientes"] = sum(
            1 for v in vencimientos if v.estado in ("vencido", "por_vencer")
        )

    return ctx
