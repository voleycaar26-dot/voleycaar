"""Cobrar: una cuota, varias juntas o por adelantado, y anular pagos."""

import uuid
from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.core.models import Temporada
from apps.padron.models import Alumno

from ..models import Cuota, Pago
from ..whatsapp import link_recordatorio

from ._comun import _sin_permiso, _datos_del_pago


@login_required
def registrar_pago(request, pk):
    if not request.user.ve_datos_economicos:
        return _sin_permiso(request)

    cuota = get_object_or_404(
        Cuota.objects.select_related("inscripcion__alumno", "inscripcion__categoria"), pk=pk
    )

    if request.method == "POST":
        # La cuota no se paga en partes: se cobra siempre el saldo completo.
        # El monto ni se lee del formulario, así no hay forma de cargar otro.
        datos, error = _datos_del_pago(request)
        if cuota.exenta or cuota.saldo <= 0:
            messages.error(request, "Esta cuota no tiene nada para cobrar.")
        elif error:
            messages.error(request, error)
        else:
            monto = cuota.saldo
            pago = Pago.objects.create(cuota=cuota, monto=monto, lote=uuid.uuid4(), **datos)
            messages.success(
                request, f"Pago de ${monto:.0f} registrado. Abajo está el recibo para la familia."
            )
            return redirect(f"{reverse('cuotas:pago', args=[cuota.pk])}#pago-{pago.pk}")

    jugador = cuota.jugador
    impagas = list(Cuota.objects.impagas().filter(inscripcion__alumno=jugador))
    return render(
        request,
        "cuotas/pago.html",
        {
            "cuota": cuota,
            "pagos": cuota.pagos.select_related("registrado_por", "anulado_por"),
            "medios": Pago.Medio.choices,
            "hoy": timezone.localdate(),
            "otras_impagas": [c for c in impagas if c.pk != cuota.pk],
            "whatsapp": link_recordatorio(jugador, impagas),
        },
    )


def _meses_adelantables(jugador):
    """
    Los meses que quedan de la temporada y todavía no tienen cuota emitida,
    para que la familia que quiere pagar el año entero lo pueda hacer.

    Arranca en el mes actual (o en el siguiente a la última cuota emitida, si
    es posterior) y termina en el cierre de la temporada. Una por inscripción
    activa con arancel: si está en dos categorías, se ofrecen las dos.
    """
    temporada = Temporada.vigente()
    if not temporada:
        return []
    hoy = timezone.localdate().replace(day=1)
    fin = temporada.fecha_fin.replace(day=1)
    opciones = []
    for inscripcion in jugador.inscripciones_vigentes(temporada):
        arancel = inscripcion.categoria.arancel_mensual or Decimal("0")
        if arancel <= 0 or not inscripcion.categoria.activa:
            continue
        emitidas = set(inscripcion.cuotas.values_list("periodo", flat=True))
        mes = max([hoy, temporada.fecha_inicio.replace(day=1)])
        while mes <= fin:
            if mes not in emitidas:
                opciones.append(
                    {
                        "clave": f"{inscripcion.pk}:{mes:%Y-%m}",
                        "inscripcion": inscripcion,
                        "periodo": mes,
                        "monto": arancel,
                    }
                )
            mes = date(mes.year + (mes.month == 12), mes.month % 12 + 1, 1)
    return sorted(opciones, key=lambda o: (o["periodo"], o["inscripcion"].categoria.nombre))


@login_required
def cobrar_varias(request, alumno_pk):
    """
    Cobrar varios meses de una vez. Es lo normal: la familia viene en
    septiembre y paga julio y agosto juntos, o en marzo paga el año entero.

    Cada cuota recibe un pago por su saldo y todos comparten lote, para salir
    en un solo recibo. Los meses adelantados se emiten acá mismo, al arancel
    de hoy; cuando después se emitan las cuotas del mes, esas ya están y no se
    tocan (la emisión saltea las existentes).
    """
    if not request.user.ve_datos_economicos:
        return _sin_permiso(request)

    jugador = get_object_or_404(Alumno, pk=alumno_pk)
    impagas = list(
        Cuota.objects.impagas()
        .filter(inscripcion__alumno=jugador)
        .select_related("inscripcion__categoria")
        .order_by("periodo")
    )
    adelantables = _meses_adelantables(jugador)
    if not impagas and not adelantables:
        messages.success(
            request, f"{jugador} no debe nada y no hay meses de la temporada para adelantar."
        )
        return redirect(jugador.get_absolute_url())

    if request.method == "POST":
        elegidas = [c for c in impagas if str(c.pk) in request.POST.getlist("cuotas")]
        pedidas = set(request.POST.getlist("adelantar"))
        adelantos = [o for o in adelantables if o["clave"] in pedidas]
        datos, error = _datos_del_pago(request)
        if not elegidas and not adelantos:
            messages.error(request, "Marcá al menos un mes.")
        elif error:
            messages.error(request, error)
        else:
            lote = uuid.uuid4()
            with transaction.atomic():
                for o in adelantos:
                    cuota, _ = Cuota.objects.get_or_create(
                        inscripcion=o["inscripcion"],
                        periodo=o["periodo"],
                        defaults={
                            "monto": o["monto"],
                            "vencimiento": o["periodo"].replace(day=10),
                            "observaciones": "Pagada por adelantado",
                        },
                    )
                    elegidas.append(cuota)
                pagos = [
                    Pago.objects.create(cuota=c, monto=c.saldo, lote=lote, **datos)
                    for c in elegidas
                    if c.saldo > 0
                ]
            if not pagos:
                messages.info(request, "Esos meses ya estaban pagos.")
                return redirect(jugador.get_absolute_url())
            total = sum(p.monto for p in pagos)
            adelantadas = f" ({len(adelantos)} por adelantado)" if adelantos else ""
            messages.success(
                request,
                f"Se cobraron {len(pagos)} cuota{'s' if len(pagos) != 1 else ''}"
                f"{adelantadas} por ${total:.0f}.",
            )
            return redirect("cuotas:recibo_listo", pk=min(p.pk for p in pagos))

    return render(
        request,
        "cuotas/cobrar_varias.html",
        {
            "jugador": jugador,
            "impagas": impagas,
            "adelantables": adelantables,
            "total": sum(c.saldo for c in impagas),
            "medios": Pago.Medio.choices,
            "hoy": timezone.localdate(),
        },
    )


@login_required
@require_POST
def anular_pago(request, pk):
    """
    Anular en vez de borrar: el pago queda a la vista, tachado, con quién lo
    anuló y por qué. La cuota vuelve a tener saldo.
    """
    if not request.user.ve_datos_economicos:
        return _sin_permiso(request)
    pago = get_object_or_404(Pago, pk=pk)
    motivo = request.POST.get("motivo", "").strip()[:200]
    if pago.anulado:
        messages.info(request, "Ese pago ya estaba anulado.")
    elif not motivo:
        messages.error(request, "Para anular un pago hay que poner el motivo.")
    else:
        pago.anulado_en = timezone.now()
        pago.anulado_por = request.user
        pago.motivo_anulacion = motivo
        pago.save(update_fields=["anulado_en", "anulado_por", "motivo_anulacion"])
        messages.success(request, f"Pago de ${pago.monto:.0f} anulado.")
    return redirect("cuotas:pago", pk=pago.cuota_id)


@login_required
@require_POST
def revisar_pago(request, pk):
    """Tesorería miró el comprobante que subió el jugador y está bien."""
    if not request.user.ve_datos_economicos:
        return _sin_permiso(request)
    pago = get_object_or_404(Pago, pk=pk, origen=Pago.Origen.PORTAL)
    if not pago.revisado_en:
        pago.revisado_en = timezone.now()
        pago.revisado_por = request.user
        pago.save(update_fields=["revisado_en", "revisado_por"])
        messages.success(request, "Pago marcado como revisado.")
    volver = request.POST.get("volver", "")
    if not url_has_allowed_host_and_scheme(volver, allowed_hosts={request.get_host()}):
        volver = reverse("cuotas:pago", args=[pago.cuota_id])
    return redirect(volver)
