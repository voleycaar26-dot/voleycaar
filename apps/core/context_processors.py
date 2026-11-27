from pathlib import Path

from django.conf import settings

from .models import Vencimiento

# Prefijo de URL → sección que se marca activa en la barra lateral.
SECCIONES = [
    ("/padron/", "padron"),
    ("/medico/", "padron"),
    ("/asistencia/", "categorias"),
    ("/calendario/", "calendario"),
    ("/cuotas/", "cuotas"),
    ("/administracion/", "administracion"),
    ("/reportes/", "reportes"),
    ("/liga/", "liga"),
    ("/utileria/", "utileria"),
    ("/categorias/", "categorias"),
    ("/institucional/", "institucional"),
    ("/seguros/", "seguros"),
    ("/temporadas/", "temporadas"),
    ("/staff/", "staff"),
    ("/actividad/", "actividad"),
]


# Lo que vive adentro del grupo "Comisión" del menú: sirve para dejarlo
# desplegado cuando se está parado en cualquiera de sus pantallas.
SECCIONES_COMISION = {
    "calendario",
    "cuotas",
    "administracion",
    "institucional",
    "reportes",
    "seguros",
    "temporadas",
    "staff",
    "actividad",
}


def _seccion(path):
    for prefijo, nombre in SECCIONES:
        if path.startswith(prefijo):
            return nombre
    return "tablero" if path == "/" else ""


def _version_estilos():
    """
    En la compu, un número que cambia cada vez que se toca estilo.css, para que
    el navegador no se quede con una copia vieja. En Render no hace falta:
    WhiteNoise ya le pone al archivo un nombre distinto en cada versión.
    """
    if not settings.DEBUG:
        return ""
    try:
        return str(int((Path(settings.BASE_DIR) / "static/css/estilo.css").stat().st_mtime))
    except OSError:
        return ""


def contexto_club(request):
    ctx = {
        "version_estilos": _version_estilos(),
        "CLUB": settings.CLUB,
        "temporada_actual": getattr(request, "temporada", None),
        "seccion": _seccion(request.path),
        "secciones_comision": SECCIONES_COMISION,
    }

    # La campanita: cuántas cosas hay para resolver (ver apps/core/avisos.py).
    if request.user.is_authenticated and not getattr(request.user, "es_jugador", False):
        from .avisos import avisos

        request.avisos = avisos(request.user)
        ctx["pendientes"] = len(request.avisos)

    return ctx
