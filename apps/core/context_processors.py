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
}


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
        "secciones_comision": SECCIONES_COMISION,
    }

    # La campana cuenta lo institucional pendiente. Lo médico queda afuera: para
    # saber el estado de un jugador hay que recorrer sus fichas, y eso no se
    # paga en cada request de cada pantalla.
    if request.user.is_authenticated and getattr(request.user, "es_subcomision", False):
        vencimientos = Vencimiento.objects.filter(resuelto=False).only(
            "fecha_vencimiento", "resuelto"
        )
        ctx["pendientes"] = sum(
            1 for v in vencimientos if v.estado in ("vencido", "por_vencer")
        )

    return ctx
