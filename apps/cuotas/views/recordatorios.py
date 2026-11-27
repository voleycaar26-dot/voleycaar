"""Recordatorios de deuda por WhatsApp."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.padron.models import Alumno

from ..models import Cuota, Recordatorio
from ..whatsapp import destinatario, link_recordatorio

from ._comun import _sin_permiso


@login_required
def recordar(request, alumno_pk):
    """
    Anota el recordatorio y abre WhatsApp con el mensaje armado.

    Pasa por acá en vez de ir directo a wa.me para que quede registrado quién
    le escribió y cuándo: si no, dos personas de la comisión le mandan el
    mismo mensaje a la misma madre el mismo día.
    """
    if not request.user.puede_editar("cuotas"):
        return _sin_permiso(request)
    jugador = get_object_or_404(Alumno, pk=alumno_pk)
    impagas = list(Cuota.objects.impagas().filter(inscripcion__alumno=jugador).order_by("periodo"))
    if not impagas:
        messages.success(request, f"{jugador} no debe nada: no hay nada que recordar.")
        return redirect(jugador.get_absolute_url())

    link = link_recordatorio(jugador, impagas)
    if not link:
        messages.error(
            request,
            f"{jugador} no tiene teléfono para escribirle. Cargá el del adulto responsable"
            f"{'' if jugador.es_menor else ' o el suyo'} y volvé a intentar.",
        )
        return redirect("padron:editar", pk=jugador.pk)

    Recordatorio.objects.create(
        alumno=jugador, deuda=sum(c.saldo for c in impagas), enviado_por=request.user
    )
    return redirect(link)


@login_required
def recordatorios(request):
    """
    Todas las que deben algo vencido, para recordarles de una sentada.
    Primero las que nunca recibieron aviso, después las de aviso más viejo.
    """
    if not request.user.ve_datos_economicos:
        return _sin_permiso(request)

    hoy = timezone.localdate()
    por_jugador = {}
    for c in (
        Cuota.objects.impagas()
        .select_related("inscripcion__alumno", "inscripcion__categoria")
        .order_by("periodo")
    ):
        por_jugador.setdefault(c.inscripcion.alumno_id, []).append(c)

    filas = []
    for cuotas in por_jugador.values():
        vencidas = [c for c in cuotas if c.vencimiento < hoy]
        if not vencidas:
            continue
        jugador = cuotas[0].jugador
        ultimo = jugador.recordatorios_deuda.select_related("enviado_por").first()
        nombre, numero = destinatario(jugador)
        filas.append(
            {
                "jugador": jugador,
                "categoria": cuotas[0].inscripcion.categoria.nombre,
                "cuotas": cuotas,
                "deuda": sum(c.saldo for c in cuotas),
                "vencido": sum(c.saldo for c in vencidas),
                "contacto": nombre,
                "tiene_telefono": bool(numero),
                "ultimo": ultimo,
                "reciente": ultimo and (timezone.now() - ultimo.enviado_en).days < 7,
            }
        )
    filas.sort(
        key=lambda f: (
            f["ultimo"] is not None,
            f["ultimo"].enviado_en if f["ultimo"] else timezone.now(),
            f["jugador"].apellido,
        )
    )
    return render(
        request,
        "cuotas/recordatorios.html",
        {
            "filas": filas,
            "total": sum(f["vencido"] for f in filas),
            "sin_telefono": sum(1 for f in filas if not f["tiene_telefono"]),
        },
    )
