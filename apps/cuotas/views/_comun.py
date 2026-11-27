"""Lo que comparten las pantallas de cuotas."""

from datetime import date

from django.contrib import messages
from django.shortcuts import redirect
from django.utils import timezone
from django.utils.dateparse import parse_date

from ..models import Pago


def _mes(crudo, por_defecto=None):
    """Acepta 'AAAA-MM' (input type=month) y devuelve el día 1 de ese mes."""
    try:
        anio, mes = crudo.split("-")[:2]
        return date(int(anio), int(mes), 1)
    except (ValueError, AttributeError):
        return por_defecto


def _sin_permiso(request):
    messages.error(request, "Los datos económicos los maneja la subcomisión.")
    return redirect("core:tablero")


def _datos_del_pago(request):
    """
    Lee monto, fecha, medio, comprobante y observaciones del formulario.
    Devuelve (datos, error). El medio se valida contra la lista: si llega
    cualquier otra cosa, el pago queda con un medio que ningún reporte agrupa.
    """
    medio = request.POST.get("medio", Pago.Medio.EFECTIVO)
    if medio not in Pago.Medio.values:
        return None, "El medio de pago no es válido."
    return {
        "fecha": parse_date(request.POST.get("fecha", "") or "") or timezone.localdate(),
        "medio": medio,
        "comprobante": request.POST.get("comprobante", "").strip()[:60],
        "observaciones": request.POST.get("observaciones", "").strip()[:200],
        "registrado_por": request.user,
    }, None
