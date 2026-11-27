"""
El portal del jugador: ver sus cuotas y pagos, subir un comprobante, bajar
recibos y el libre deuda, ver su apto y mandar uno nuevo, y sus números del
sorteo.

Muestra lo mínimo a propósito: nada de alergias, medicación ni teléfonos. Y
todo se filtra por `request.user.jugador`: no hay forma de pedir datos de
otro cambiando un número en la dirección.
"""

import uuid
from functools import wraps

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.cuotas.models import Cuota, NumeroSorteo, Pago, Sorteo
from apps.cuotas.sorteo import DIA_DE_CORTE, chances_por_fecha
from apps.cuotas.views.documentos import cuotas_vencidas, pdf_libre_deuda, pdf_recibo
from apps.medico.models import AptoEnviado

from .forms import CorreoForm, RegistroForm, SubirAptoForm, SubirPagoForm

LIMITE_GLOBAL = 100  # intentos fallidos por hora entre todos, por si cambian de IP


def _ip(request):
    reenviada = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return reenviada.split(",")[0].strip() or request.META.get("REMOTE_ADDR", "")


def solo_jugador(vista):
    @wraps(vista)
    def envuelta(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"/entrar/?next={request.path}")
        if not request.user.es_jugador:
            messages.info(request, "El portal es para los jugadores. Vos entrás por el resto de la app.")
            return redirect("core:tablero")
        return vista(request, request.user.jugador, *args, **kwargs)

    return envuelta


def registro(request):
    if request.user.is_authenticated:
        if request.user.es_jugador:
            return redirect("portal:inicio")
        # Alguien de la comisión con la sesión abierta: se le explica en vez
        # de mandarlo al tablero sin decir nada.
        return render(request, "portal/registro.html", {"sesion_abierta": True})
    bloqueado = cache.get("portal-registro-global", 0) >= LIMITE_GLOBAL
    form = RegistroForm(request.POST or None, ip=_ip(request))
    if request.method == "POST" and not bloqueado:
        if form.is_valid():
            usuario = form.crear_cuenta()
            login(request, usuario, backend="django.contrib.auth.backends.ModelBackend")
            messages.success(request, f"¡Listo, {usuario.first_name}! Tu cuenta quedó creada. "
                                      "La próxima vez entrás con tu DNI y tu contraseña.")
            return redirect("portal:inicio")
        if form.jugador is None and form.non_field_errors():
            cache.set("portal-registro-global", cache.get("portal-registro-global", 0) + 1, 60 * 60)
    return render(request, "portal/registro.html", {"form": form, "bloqueado": bloqueado})


@solo_jugador
def inicio(request, jugador):
    return render(request, "portal/inicio.html", _contexto_inicio(jugador))


def vista_previa(request, alumno_pk):
    """
    La subcomisión ve el portal tal como lo ve ese jugador, sin entrar con su
    cuenta. Sirve para ayudar a una familia por teléfono. Es solo para mirar:
    los botones no hacen nada.
    """
    from apps.padron.models import Alumno

    if not request.user.is_authenticated:
        return redirect(f"/entrar/?next={request.path}")
    if not (request.user.puede_ver("padron") and request.user.puede_ver("cuotas")):
        messages.error(request, "La vista previa del portal pide ver el Padrón y la Cobranza.")
        return redirect("core:tablero")
    jugador = get_object_or_404(Alumno, pk=alumno_pk)
    contexto = _contexto_inicio(jugador)
    contexto["vista_previa"] = True
    return render(request, "portal/inicio.html", contexto)


def _contexto_inicio(jugador):
    hoy = timezone.localdate()
    cuotas = list(
        Cuota.objects.con_saldo()
        .filter(inscripcion__alumno=jugador)
        .select_related("inscripcion__categoria")
        .prefetch_related("pagos")
        .order_by("-periodo")
    )
    impagas = [c for c in cuotas if not c.exenta and c.saldo > 0]
    vencidas = [c for c in impagas if c.vencimiento < hoy]

    # El empujón para pagar temprano: cuántas chances suma si paga hoy.
    del_mes = next((c for c in impagas if (c.periodo.year, c.periodo.month) == (hoy.year, hoy.month)), None)
    chances_hoy = chances_por_fecha(hoy, del_mes.periodo) if del_mes else 0
    if del_mes and [c for c in vencidas if c.periodo < del_mes.periodo]:
        chances_hoy = 0  # con deuda anterior no entra

    numeros = {}
    for n in NumeroSorteo.objects.filter(alumno=jugador).select_related("sorteo").order_by("numero"):
        numeros.setdefault(n.sorteo_id, []).append(n.numero)
    sorteos = [
        {"sorteo": s, "numeros": numeros.get(s.pk, []),
         "gano": [p for p in s.premios if p["ganador"] == jugador]}
        for s in Sorteo.objects.filter(periodo__year=hoy.year)
        .select_related("ganador_1", "ganador_2", "ganador_3").order_by("-periodo")
    ]

    return {
        "jugador": jugador,
        "categorias": jugador.categorias_texto(),
        "cuotas": cuotas,
        "impagas": impagas,
        "deuda": sum(c.saldo for c in impagas),
        "vencidas": vencidas,
        "del_mes": del_mes,
        "chances_hoy": chances_hoy,
        "dia_de_corte": DIA_DE_CORTE,
        "ficha": jugador.ficha_medica_actual,
        "apto_enviado": jugador.aptos_enviados.first(),
        "sorteos": sorteos,
        "hoy": hoy,
    }


@solo_jugador
def subir_pago(request, jugador):
    impagas = list(
        Cuota.objects.impagas().filter(inscripcion__alumno=jugador)
        .select_related("inscripcion__categoria").order_by("periodo")
    )
    if not impagas:
        messages.success(request, "No tenés cuotas para pagar. ¡Estás al día!")
        return redirect("portal:inicio")

    form = SubirPagoForm(request.POST or None, request.FILES or None)
    if request.method == "POST":
        elegidas = [c for c in impagas if str(c.pk) in request.POST.getlist("cuotas")]
        if not elegidas:
            messages.error(request, "Marcá qué cuota o cuotas pagaste.")
        elif form.is_valid():
            hoy = timezone.localdate()
            lote = uuid.uuid4()
            with transaction.atomic():
                pagos = []
                for c in elegidas:
                    pago = Pago(
                        cuota=c,
                        monto=c.saldo,  # la cuota se paga completa
                        # La fecha es la de hoy y no se elige: es la que cuenta
                        # para las chances del sorteo.
                        fecha=hoy,
                        medio=form.cleaned_data["medio"],
                        comprobante=form.cleaned_data["numero_operacion"].strip()[:60],
                        origen=Pago.Origen.PORTAL,
                        registrado_por=request.user,
                        lote=lote,
                    )
                    if not pagos:
                        pago.archivo = form.cleaned_data["archivo"]
                    else:
                        pago.archivo.name = pagos[0].archivo.name  # el mismo comprobante
                    pago.save()
                    pagos.append(pago)
            total = sum(p.monto for p in pagos)
            messages.success(
                request,
                f"¡Gracias! Registramos tu pago de ${total:.0f}. Ya podés bajar el recibo. "
                "Tesorería va a revisar el comprobante.",
            )
            return redirect("portal:inicio")

    return render(
        request,
        "portal/subir_pago.html",
        {"form": form, "impagas": impagas, "jugador": jugador,
         "chances_hoy": {c.pk: chances_por_fecha(timezone.localdate(), c.periodo) for c in impagas}},
    )


@solo_jugador
def recibo(request, jugador, pk):
    pago = get_object_or_404(
        Pago.objects.vigentes().select_related("cuota__inscripcion__alumno"),
        pk=pk, cuota__inscripcion__alumno=jugador,
    )
    return pdf_recibo(pago)


@solo_jugador
def libre_deuda(request, jugador):
    vencidas = cuotas_vencidas(jugador)
    if vencidas:
        messages.error(
            request,
            f"Para el libre deuda no tiene que haber cuotas vencidas. Debés ${sum(c.saldo for c in vencidas):.0f}.",
        )
        return redirect("portal:inicio")
    return pdf_libre_deuda(jugador, "el portal de jugadores")


@solo_jugador
def subir_apto(request, jugador):
    form = SubirAptoForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            # Si había uno sin revisar, el nuevo lo reemplaza.
            jugador.aptos_enviados.filter(estado=AptoEnviado.Estado.PENDIENTE).update(
                estado=AptoEnviado.Estado.RECHAZADO,
                motivo_rechazo="Reemplazado por uno nuevo que mandó el jugador.",
                revisado_en=timezone.now(),
            )
            AptoEnviado.objects.create(
                alumno=jugador,
                archivo=form.cleaned_data["archivo"],
                comentario=form.cleaned_data["comentario"],
                subido_por=request.user,
            )
        messages.success(request, "Recibimos tu certificado. La subcomisión lo va a revisar y te queda el apto cargado.")
        return redirect("portal:inicio")
    return render(request, "portal/subir_apto.html", {"form": form, "jugador": jugador,
                                                       "ficha": jugador.ficha_medica_actual})


@solo_jugador
def correo(request, jugador):
    """Cargar o cambiar el correo de la cuenta (para recuperar la contraseña)."""
    form = CorreoForm(request.POST or None, initial={"email": request.user.email})
    if request.method == "POST" and form.is_valid():
        request.user.email = form.cleaned_data["email"]
        request.user.save(update_fields=["email"])
        messages.success(request, "Listo, guardamos tu correo.")
        return redirect("portal:inicio")
    return render(request, "portal/correo.html", {"form": form})


# --- Del lado de la subcomisión ----------------------------------------------


@login_required
@require_POST
def desvincular(request, alumno_pk):
    """
    Da de baja la cuenta del portal de un jugador (por ejemplo, si la creó
    otra persona con su DNI). El jugador puede volver a registrarse.
    """
    from apps.padron.models import Alumno
    from apps.usuarios.models import Usuario

    if not request.user.puede_editar("padron"):
        return redirect("core:tablero")
    jugador = get_object_or_404(Alumno, pk=alumno_pk)
    cuenta = Usuario.objects.filter(jugador=jugador).first()
    if cuenta:
        cuenta.jugador = None
        cuenta.habilitado = False
        cuenta.is_active = False
        # Libera el DNI como nombre de usuario para que pueda registrarse de nuevo.
        cuenta.username = f"{cuenta.username}-baja-{cuenta.pk}"
        cuenta.save()
        messages.success(request, f"Se dio de baja la cuenta del portal de {jugador}. Puede volver a registrarse.")
    return redirect(jugador.get_absolute_url())
