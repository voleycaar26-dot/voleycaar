"""Los papeles para la familia: recibo de pago y certificado de libre deuda."""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.medico.pdf import WeasyPrintNoDisponible, render_pdf
from apps.padron.models import Alumno

from ..models import Cuota, Pago

from ._comun import _sin_permiso


@login_required
def recibo_listo(request, pk):
    """Pantalla intermedia después de cobrar varios meses: el recibo a mano."""
    if not request.user.ve_datos_economicos:
        return _sin_permiso(request)
    pago = get_object_or_404(Pago.objects.select_related("cuota__inscripcion__alumno"), pk=pk)
    pagos = list(pago.del_mismo_recibo())
    return render(
        request,
        "cuotas/recibo_listo.html",
        {"pago": pago, "pagos": pagos, "jugador": pago.cuota.jugador,
         "total": sum(p.monto for p in pagos)},
    )


def pdf_recibo(pago):
    """El PDF del recibo de `pago` (y los de su mismo lote). Lo usa también el portal."""
    pagos = list(pago.del_mismo_recibo())
    jugador = pago.cuota.jugador
    numero = min(p.pk for p in pagos)
    contexto = {
        "numero": f"{numero:06d}",
        "jugador": jugador,
        "tutor": jugador.tutor_principal,
        "pagos": pagos,
        "pago": pagos[0],
        "total": sum(p.monto for p in pagos),
        "CLUB": settings.CLUB,
        "hoy": timezone.localdate(),
    }
    try:
        return render_pdf(
            "cuotas/pdf_recibo.html",
            contexto,
            f"recibo-{numero:06d}-{jugador.apellido}-{jugador.nombre}.pdf".lower().replace(" ", "-"),
        )
    except WeasyPrintNoDisponible as exc:
        return HttpResponse(f"<h3>No se pudo generar el PDF</h3><p>{exc}</p>", status=503)


def cuotas_vencidas(jugador):
    return list(Cuota.objects.vencidas().filter(inscripcion__alumno=jugador))


def pdf_libre_deuda(jugador, emitido_por):
    """El PDF del libre deuda. Quien llama ya chequeó que no deba nada vencido."""
    hoy = timezone.localdate()
    cuotas = Cuota.objects.con_saldo().filter(inscripcion__alumno=jugador)
    ultima_paga = (
        cuotas.filter(Q(exenta=True) | Q(_saldo__lte=0)).order_by("-periodo").first()
    )
    por_vencer = list(cuotas.filter(exenta=False, _saldo__gt=0).order_by("periodo"))
    contexto = {
        "jugador": jugador,
        "tutor": jugador.tutor_principal,
        "categorias": jugador.categorias_texto(),
        "ultima_paga": ultima_paga,
        "por_vencer": por_vencer,
        "sin_cuotas": not cuotas.exists(),
        "emitido_por": emitido_por,
        "CLUB": settings.CLUB,
        "hoy": hoy,
    }
    nombre = f"libre-deuda-{jugador.apellido}-{jugador.nombre}-{hoy:%Y-%m-%d}.pdf"
    try:
        return render_pdf("cuotas/pdf_libre_deuda.html", contexto, nombre.lower().replace(" ", "-"))
    except WeasyPrintNoDisponible as exc:
        return HttpResponse(f"<h3>No se pudo generar el PDF</h3><p>{exc}</p>", status=503)


@login_required
def recibo(request, pk):
    """El recibo en PDF, para mandarle a la familia o imprimir."""
    if not request.user.ve_datos_economicos:
        return _sin_permiso(request)
    pago = get_object_or_404(
        Pago.objects.select_related("cuota__inscripcion__alumno", "registrado_por"), pk=pk
    )
    if any(p.anulado for p in pago.del_mismo_recibo()):
        messages.error(request, "Ese pago está anulado: no se puede emitir el recibo.")
        return redirect("cuotas:pago", pk=pago.cuota_id)
    return pdf_recibo(pago)


@login_required
def libre_deuda(request, alumno_pk):
    """
    Certificado de libre deuda: no debe ninguna cuota vencida a la fecha.

    Se pide para el pase a otro club, para algunos torneos y cuando la familia
    lo necesita. Si debe algo no se emite: un libre deuda que miente es peor
    que no tener ninguno, porque después el club no puede reclamar.
    """
    if not request.user.ve_datos_economicos:
        return _sin_permiso(request)
    jugador = get_object_or_404(Alumno, pk=alumno_pk)

    vencidas = cuotas_vencidas(jugador)
    if vencidas:
        deuda = sum(c.saldo for c in vencidas)
        messages.error(
            request,
            f"No se puede emitir el libre deuda: {jugador} debe ${deuda:.0f} "
            f"en {len(vencidas)} cuota{'s' if len(vencidas) != 1 else ''} vencida"
            f"{'s' if len(vencidas) != 1 else ''}.",
        )
        return redirect(jugador.get_absolute_url())
    return pdf_libre_deuda(jugador, request.user)


@login_required
def comprobante(request, pk):
    """El comprobante que subió el jugador con su pago. Lo ve tesorería."""
    if not request.user.ve_datos_economicos:
        return _sin_permiso(request)
    from apps.medico.views import _entregar_archivo

    pago = get_object_or_404(Pago.objects.select_related("cuota__inscripcion__alumno"), pk=pk)
    if not pago.archivo:
        messages.error(request, "Ese pago no tiene comprobante adjunto.")
        return redirect("cuotas:pago", pk=pago.cuota_id)
    j = pago.cuota.jugador
    return _entregar_archivo(pago.archivo, f"comprobante-{pago.pk}-{j.apellido}-{j.nombre}")
