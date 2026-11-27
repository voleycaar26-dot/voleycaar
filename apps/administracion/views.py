"""
La caja del club, mes a mes y en el año.

Los ingresos se arman de dos fuentes: los **cobros de cuotas**, que se leen de
Cobranza, y los **movimientos** cargados acá. Los egresos salen todos de acá.
Nunca se copia un pago de cuota a un movimiento: sería la misma plata contada
dos veces.
"""

from calendar import monthrange
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.agenda.models import Evento
from apps.cuotas.models import Pago

from .models import Movimiento

MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]


def _rango(anio, mes):
    if mes:
        return date(anio, mes, 1), date(anio, mes, monthrange(anio, mes)[1])
    return date(anio, 1, 1), date(anio, 12, 31)


def _puede(usuario):
    return usuario.ve_datos_economicos


@login_required
def caja(request):
    if not request.user.is_authenticated:
        return redirect("usuarios:entrar")
    if not _puede(request.user):
        messages.error(request, "La caja la manejan la subcomisión y tesorería.")
        return redirect("core:tablero")

    hoy = timezone.localdate()
    try:
        anio = int(request.GET.get("anio") or hoy.year)
    except ValueError:
        anio = hoy.year
    try:
        mes = int(request.GET.get("mes") or 0) or None
        if mes and not 1 <= mes <= 12:
            mes = None
    except ValueError:
        mes = None

    desde, hasta = _rango(anio, mes)

    movimientos = Movimiento.objects.filter(fecha__gte=desde, fecha__lte=hasta)
    rubro = request.GET.get("rubro", "")
    if rubro:
        movimientos = movimientos.filter(rubro=rubro)

    # Los cobros de cuotas son ingreso, y viven en Cobranza.
    cuotas = Pago.objects.vigentes().filter(fecha__gte=desde, fecha__lte=hasta)
    cobrado = cuotas.aggregate(n=Sum("monto"))["n"] or Decimal("0")

    # Los movimientos de un evento no son plata aparte: son movimientos del mes
    # como cualquier otro y ya entran en los totales. Se separan solo para que
    # se vea de dónde salió el saldo, que es la pregunta de la reunión.
    ingresos_evento = (
        movimientos.filter(
            tipo=Movimiento.Tipo.INGRESO, evento__isnull=False
        ).aggregate(n=Sum("monto"))["n"]
        or Decimal("0")
    )
    egresos_evento = (
        movimientos.filter(
            tipo=Movimiento.Tipo.EGRESO, evento__isnull=False
        ).aggregate(n=Sum("monto"))["n"]
        or Decimal("0")
    )
    otros_ingresos = (
        movimientos.filter(tipo=Movimiento.Tipo.INGRESO).aggregate(n=Sum("monto"))["n"]
        or Decimal("0")
    )
    egresos = (
        movimientos.filter(tipo=Movimiento.Tipo.EGRESO).aggregate(n=Sum("monto"))["n"]
        or Decimal("0")
    )
    ingresos = cobrado + otros_ingresos

    por_rubro = []
    for valor, etiqueta in Movimiento.Rubro.choices:
        total = movimientos.filter(
            tipo=Movimiento.Tipo.EGRESO, rubro=valor
        ).aggregate(n=Sum("monto"))["n"] or Decimal("0")
        if total:
            por_rubro.append(
                {
                    "etiqueta": etiqueta,
                    "rubro": valor,
                    "total": total,
                    "porcentaje": round(total * 100 / egresos) if egresos else 0,
                }
            )
    por_rubro.sort(key=lambda r: r["total"], reverse=True)

    # En el anual, el mes a mes. Es lo que se lleva a la reunión de comisión.
    meses = []
    if not mes:
        for numero in range(1, 13):
            m_desde, m_hasta = _rango(anio, numero)
            m_cuotas = Pago.objects.vigentes().filter(
                fecha__gte=m_desde, fecha__lte=m_hasta
            ).aggregate(n=Sum("monto"))["n"] or Decimal("0")
            del_mes = Movimiento.objects.filter(fecha__gte=m_desde, fecha__lte=m_hasta)
            m_otros = del_mes.filter(tipo=Movimiento.Tipo.INGRESO).aggregate(
                n=Sum("monto")
            )["n"] or Decimal("0")
            m_egresos = del_mes.filter(tipo=Movimiento.Tipo.EGRESO).aggregate(
                n=Sum("monto")
            )["n"] or Decimal("0")
            if not (m_cuotas or m_otros or m_egresos):
                continue
            meses.append(
                {
                    "nombre": MESES[numero - 1],
                    "numero": numero,
                    "ingresos": m_cuotas + m_otros,
                    "egresos": m_egresos,
                    "saldo": m_cuotas + m_otros - m_egresos,
                }
            )

    return render(
        request,
        "administracion/caja.html",
        {
            "anio": anio,
            "mes": mes,
            "nombre_mes": MESES[mes - 1] if mes else None,
            "meses_choices": list(enumerate(MESES, start=1)),
            "anios": range(hoy.year + 1, hoy.year - 5, -1),
            "es_anual": mes is None,
            "desde": desde,
            "hasta": hasta,
            "cobrado": cobrado,
            "otros_ingresos": otros_ingresos,
            "ingresos_evento": ingresos_evento,
            "ingresos_sueltos": otros_ingresos - ingresos_evento,
            "egresos_evento": egresos_evento,
            "saldo_eventos": ingresos_evento - egresos_evento,
            "ingresos": ingresos,
            "egresos": egresos,
            "saldo": ingresos - egresos,
            "por_rubro": por_rubro,
            "movimientos": movimientos.select_related("cargado_por"),
            "pagos_cuotas": cuotas.select_related(
                "cuota__inscripcion__alumno"
            ).order_by("-fecha")[:20],
            "cantidad_pagos": cuotas.count(),
            "rubros": Movimiento.Rubro.choices,
            "filtro_rubro": rubro,
            "meses": meses,
            "eventos": eventos_con_cuenta(desde, hasta),
        },
    )


def eventos_con_cuenta(desde, hasta):
    """Los eventos del período que movieron plata, con su saldo."""
    eventos = (
        Evento.objects.filter(movimientos__isnull=False, fecha__gte=desde, fecha__lte=hasta)
        .distinct()
        .order_by("-fecha")
    )
    return [{"evento": e, "cuenta": e.cuenta} for e in eventos]


@login_required
def cuenta_evento(request, pk):
    """La cuenta corriente de un evento: todo lo que entró y todo lo que salió."""
    if not request.user.is_authenticated:
        return redirect("usuarios:entrar")
    if not _puede(request.user):
        messages.error(request, "La caja la manejan la subcomisión y tesorería.")
        return redirect("core:tablero")

    evento = get_object_or_404(Evento, pk=pk)
    return render(
        request,
        "administracion/evento.html",
        {
            "evento": evento,
            "cuenta": evento.cuenta,
            "movimientos": evento.movimientos.select_related("cargado_por").order_by(
                "fecha", "tipo"
            ),
        },
    )


@login_required
def movimiento(request, pk=None):
    """Alta y edición de un movimiento de caja."""
    if not request.user.is_authenticated:
        return redirect("usuarios:entrar")
    if not _puede(request.user):
        messages.error(request, "La caja la manejan la subcomisión y tesorería.")
        return redirect("core:tablero")

    obj = get_object_or_404(Movimiento, pk=pk) if pk else None

    if request.method == "POST":
        try:
            monto = Decimal(request.POST.get("monto", "").replace(",", "."))
        except (InvalidOperation, AttributeError):
            monto = Decimal("0")
        descripcion = request.POST.get("descripcion", "").strip()
        fecha = parse_date(request.POST.get("fecha", "") or "")
        tipo = request.POST.get("tipo")

        if monto <= 0:
            messages.error(request, "El monto tiene que ser mayor a cero.")
        elif not descripcion or not fecha or tipo not in Movimiento.Tipo.values:
            messages.error(request, "Faltan datos: tipo, descripción o fecha.")
        else:
            datos = {
                "tipo": tipo,
                "rubro": request.POST.get("rubro", Movimiento.Rubro.OTRO),
                "fecha": fecha,
                "descripcion": descripcion[:150],
                "monto": monto,
                "medio": request.POST.get("medio", Movimiento.Medio.EFECTIVO),
                "comprobante": request.POST.get("comprobante", "").strip()[:60],
                "entidad": request.POST.get("entidad", "").strip()[:90],
                "observaciones": request.POST.get("observaciones", "").strip()[:200],
                "evento": Evento.objects.filter(pk=request.POST.get("evento")).first(),
            }
            if obj:
                for campo, valor in datos.items():
                    setattr(obj, campo, valor)
                obj.save()
                messages.success(request, "Movimiento actualizado.")
            else:
                Movimiento.objects.create(cargado_por=request.user, **datos)
                messages.success(request, "Movimiento cargado.")
            return redirect(f"/administracion/?anio={fecha.year}&mes={fecha.month}")

    return render(
        request,
        "administracion/movimiento.html",
        {
            "movimiento": obj,
            "tipos": Movimiento.Tipo.choices,
            "rubros": Movimiento.Rubro.choices,
            "medios": Movimiento.Medio.choices,
            "eventos": Evento.objects.order_by("-fecha")[:60],
            "evento_elegido": request.GET.get("evento", ""),
            "hoy": timezone.localdate(),
        },
    )


@login_required
def borrar(request, pk):
    if not request.user.is_authenticated:
        return redirect("usuarios:entrar")
    if not _puede(request.user):
        messages.error(request, "La caja la manejan la subcomisión y tesorería.")
        return redirect("core:tablero")
    obj = get_object_or_404(Movimiento, pk=pk)
    if request.method == "POST":
        obj.delete()
        messages.success(request, "Movimiento borrado.")
    return redirect("administracion:caja")


@login_required
def copia_seguridad(request):
    """
    Descarga un archivo con todos los datos. Solo la subcomisión: adentro hay
    datos de salud de menores, DNI y teléfonos, igual que en el padrón.
    """
    if not request.user.es_subcomision:
        messages.error(request, "La copia de seguridad la baja solo la subcomisión.")
        return redirect("core:tablero")

    from .copia import generar

    hoy = timezone.localdate()
    respuesta = HttpResponse(generar(), content_type="application/json; charset=utf-8")
    respuesta["Content-Disposition"] = f'attachment; filename="copia-caar-voley-{hoy:%Y-%m-%d}.json"'
    return respuesta
