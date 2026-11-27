"""
Pantallas de cuotas y pagos.

Todo acá adentro pasa por `DatosEconomicosMixin`: lo económico lo ven la
subcomisión y tesorería. El profesor queda afuera a propósito — en clubes
chicos donde circula efectivo, separar los accesos evita conflictos personales
reales.
"""

import uuid
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.formats import date_format
from django.views.decorators.http import require_POST
from django.views.generic import ListView

from apps.core.models import Categoria, Temporada
from apps.medico.pdf import WeasyPrintNoDisponible, render_pdf
from apps.padron.models import Alumno, Inscripcion
from apps.usuarios.mixins import DatosEconomicosMixin

from .models import Cuota, NumeroSorteo, Pago, Participacion, Recordatorio, Sorteo
from .sorteo import evaluar, repartir_numeros, sortear, ya_se_puede_sortear
from .whatsapp import destinatario, link_ganador, link_recordatorio


def _mes(crudo, por_defecto=None):
    """Acepta 'AAAA-MM' (input type=month) y devuelve el día 1 de ese mes."""
    try:
        anio, mes = crudo.split("-")[:2]
        return date(int(anio), int(mes), 1)
    except (ValueError, AttributeError):
        return por_defecto


class CuotaListView(DatosEconomicosMixin, ListView):
    model = Cuota
    template_name = "cuotas/lista.html"
    context_object_name = "cuotas"
    paginate_by = 100

    def get_queryset(self):
        qs = (
            Cuota.objects.con_saldo()
            .select_related("inscripcion__alumno", "inscripcion__categoria")
            .prefetch_related("pagos")
        )

        periodo = _mes(self.request.GET.get("periodo", ""))
        if periodo:
            qs = qs.filter(periodo=periodo)

        categoria = self.request.GET.get("categoria")
        if categoria:
            qs = qs.filter(inscripcion__categoria_id=categoria)

        buscado = self.request.GET.get("q", "").strip()
        if buscado:
            qs = qs.filter(
                Q(inscripcion__alumno__apellido__icontains=buscado)
                | Q(inscripcion__alumno__nombre__icontains=buscado)
                | Q(inscripcion__alumno__dni__icontains=buscado)
            )

        estado = self.request.GET.get("estado", "")
        hoy = timezone.localdate()
        if estado == "vencida":
            qs = qs.filter(exenta=False, _saldo__gt=0, vencimiento__lt=hoy)
        elif estado == "impaga":
            qs = qs.filter(exenta=False, _saldo__gt=0)
        elif estado == "pagada":
            qs = qs.filter(exenta=False, _saldo__lte=0)
        elif estado == "exenta":
            qs = qs.filter(exenta=True)

        return qs.order_by(
            "-periodo", "inscripcion__alumno__apellido", "inscripcion__alumno__nombre"
        )

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        # Los totales se calculan sobre el filtro, no sobre la página: si se
        # miran las vencidas de Sub-15, el total tiene que ser el de eso.
        filtradas = self.get_queryset()
        emitido, cobrado = filtradas.totales()
        resumen = {"cantidad": filtradas.count()}
        exento = (
            Cuota.objects.filter(pk__in=filtradas.filter(exenta=True).values("pk"))
            .aggregate(n=Sum("monto"))["n"]
            or Decimal("0")
        )

        # Un link de WhatsApp por jugador con deuda, que junta todo lo que debe
        # (no solo la fila que se está mirando).
        en_pagina = ctx["object_list"]
        con_deuda = {c.inscripcion.alumno_id for c in en_pagina if not c.exenta and c.saldo > 0}
        deudas = {}
        for c in (
            Cuota.objects.impagas()
            .filter(inscripcion__alumno_id__in=con_deuda)
            .order_by("periodo")
        ):
            deudas.setdefault(c.inscripcion.alumno_id, []).append(c)
        for c in en_pagina:
            if c.inscripcion.alumno_id in deudas:
                debe = deudas[c.inscripcion.alumno_id]
                c.whatsapp = bool(link_recordatorio(c.jugador, debe))
                c.varias = len(debe) if len(debe) > 1 else 0

        temporada = Temporada.vigente()
        ctx.update(
            {
                "emitido": emitido,
                "cobrado": cobrado,
                "exento": exento,
                "adeudado": emitido - cobrado - exento,
                "cantidad": resumen["cantidad"] or 0,
                "categorias": Categoria.objects.filter(temporada=temporada).order_by(
                    "orden", "nombre"
                ),
                # Solo los meses que tienen cuotas: elegir uno vacío no sirve.
                "periodos": Cuota.objects.order_by("-periodo")
                .values_list("periodo", flat=True)
                .distinct(),
                "filtro_periodo": self.request.GET.get("periodo", ""),
                "filtro_categoria": self.request.GET.get("categoria", ""),
                "filtro_estado": self.request.GET.get("estado", ""),
                "buscado": self.request.GET.get("q", ""),
                "mes_actual": timezone.localdate().strftime("%Y-%m"),
            }
        )
        return ctx


@login_required
def generar(request):
    """
    Emite las cuotas de un mes para todas las inscripciones activas.

    Es idempotente: la que ya existe no se toca. Volver a correrlo después de
    inscribir a un jugador nuevo le emite solo la suya, sin pisar montos ya
    cobrados.
    """
    if not request.user.ve_datos_economicos:
        messages.error(request, "Los datos económicos los maneja la subcomisión.")
        return redirect("core:tablero")

    temporada = Temporada.vigente()
    hoy = timezone.localdate()
    categorias = Categoria.objects.filter(temporada=temporada, activa=True).order_by(
        "orden", "nombre"
    )

    contexto = {
        "categorias": categorias,
        "temporada": temporada,
        "mes_sugerido": hoy.strftime("%Y-%m"),
        "vencimiento_sugerido": (hoy.replace(day=10)).strftime("%Y-%m-%d"),
    }

    if request.method != "POST":
        return render(request, "cuotas/generar.html", contexto)

    periodo = _mes(request.POST.get("periodo", ""))
    vencimiento = parse_date(request.POST.get("vencimiento", "") or "")
    if not periodo or not vencimiento:
        messages.error(request, "Faltan el mes o la fecha de vencimiento.")
        return render(request, "cuotas/generar.html", contexto)

    inscripciones = Inscripcion.objects.filter(
        activa=True, categoria__temporada=temporada, categoria__activa=True
    ).select_related("alumno", "categoria")

    categoria_pk = request.POST.get("categoria")
    if categoria_pk:
        inscripciones = inscripciones.filter(categoria_id=categoria_pk)

    simular = bool(request.POST.get("simular"))
    nuevas, existentes, sin_arancel = [], 0, []

    with transaction.atomic():
        for inscripcion in inscripciones:
            if Cuota.objects.filter(inscripcion=inscripcion, periodo=periodo).exists():
                existentes += 1
                continue
            arancel = inscripcion.categoria.arancel_mensual or Decimal("0")
            if arancel <= 0:
                sin_arancel.append(inscripcion)
                continue
            nuevas.append(inscripcion)
            if not simular:
                Cuota.objects.create(
                    inscripcion=inscripcion,
                    periodo=periodo,
                    monto=arancel,
                    vencimiento=vencimiento,
                )
        if simular:
            transaction.set_rollback(True)

    contexto.update(
        {
            "resultado": {
                "periodo": periodo,
                "vencimiento": vencimiento,
                "simulado": simular,
                "nuevas": nuevas,
                "existentes": existentes,
                "sin_arancel": sin_arancel,
                "total": sum((i.categoria.arancel_mensual or 0) for i in nuevas),
            },
            "mes_sugerido": request.POST.get("periodo", contexto["mes_sugerido"]),
            "vencimiento_sugerido": request.POST.get(
                "vencimiento", contexto["vencimiento_sugerido"]
            ),
        }
    )

    if not simular and nuevas:
        messages.success(
            request,
            f"{len(nuevas)} cuota{'s' if len(nuevas) != 1 else ''} emitida"
            f"{'s' if len(nuevas) != 1 else ''} para {periodo:%m/%Y}.",
        )
    return render(request, "cuotas/generar.html", contexto)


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


@login_required
def recibo(request, pk):
    """El recibo en PDF, para mandarle a la familia o imprimir."""
    if not request.user.ve_datos_economicos:
        return _sin_permiso(request)
    pago = get_object_or_404(
        Pago.objects.select_related("cuota__inscripcion__alumno", "registrado_por"), pk=pk
    )
    pagos = list(pago.del_mismo_recibo())
    if any(p.anulado for p in pagos):
        messages.error(request, "Ese pago está anulado: no se puede emitir el recibo.")
        return redirect("cuotas:pago", pk=pago.cuota_id)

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

    hoy = timezone.localdate()
    vencidas = list(Cuota.objects.vencidas().filter(inscripcion__alumno=jugador))
    if vencidas:
        deuda = sum(c.saldo for c in vencidas)
        messages.error(
            request,
            f"No se puede emitir el libre deuda: {jugador} debe ${deuda:.0f} "
            f"en {len(vencidas)} cuota{'s' if len(vencidas) != 1 else ''} vencida"
            f"{'s' if len(vencidas) != 1 else ''}.",
        )
        return redirect(jugador.get_absolute_url())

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
        "emitido_por": request.user,
        "CLUB": settings.CLUB,
        "hoy": hoy,
    }
    nombre = f"libre-deuda-{jugador.apellido}-{jugador.nombre}-{hoy:%Y-%m-%d}.pdf"
    try:
        return render_pdf("cuotas/pdf_libre_deuda.html", contexto, nombre.lower().replace(" ", "-"))
    except WeasyPrintNoDisponible as exc:
        return HttpResponse(f"<h3>No se pudo generar el PDF</h3><p>{exc}</p>", status=503)


@login_required
def recordar(request, alumno_pk):
    """
    Anota el recordatorio y abre WhatsApp con el mensaje armado.

    Pasa por acá en vez de ir directo a wa.me para que quede registrado quién
    le escribió y cuándo: si no, dos personas de la comisión le mandan el
    mismo mensaje a la misma madre el mismo día.
    """
    if not request.user.ve_datos_economicos:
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


# --- Sorteo mensual -----------------------------------------------------------


def _puede_ver_sorteos(request):
    return request.user.ve_datos_economicos


@login_required
def sorteos(request):
    """
    El sorteo del mes: elegir el mes, ver quién participa y con cuántas
    chances (y quién no, con el motivo), cargar los premios y armar la lista.
    """
    if not _puede_ver_sorteos(request):
        return _sin_permiso(request)

    hechos = Sorteo.objects.select_related("ganador_1", "ganador_2", "ganador_3").order_by("-periodo")
    armados = {s.periodo for s in hechos}
    meses = list(Cuota.objects.order_by("-periodo").values_list("periodo", flat=True).distinct())
    pendientes = [m for m in meses if m not in armados]

    periodo = _mes(request.GET.get("periodo", "")) or next(
        (m for m in pendientes if ya_se_puede_sortear(m)[0]), pendientes[0] if pendientes else None
    )
    contexto = {
        "hechos": hechos,
        "pendientes": pendientes,
        "periodo": periodo,
        "anios": sorted({s.periodo.year for s in hechos}, reverse=True),
    }

    if periodo:
        existente = next((s for s in hechos if s.periodo == periodo), None)
        if existente:
            return redirect("cuotas:sorteo", pk=existente.pk)
        participantes, excluidos = evaluar(periodo)
        se_puede, corte = ya_se_puede_sortear(periodo)
        total = sum(p["chances"] for p in participantes)
        for p in participantes:
            p["numeros"] = round(1000 * p["chances"] / total) if total else 0
        contexto.update(
            {
                "participantes": participantes,
                "total_chances": total,
                "excluidos": excluidos,
                "se_puede": se_puede,
                "corte": corte,
            }
        )
    return render(request, "cuotas/sorteos.html", contexto)


@login_required
@require_POST
def armar_sorteo(request):
    """Paso 1: reparte los mil números según las chances. No se rehace."""
    if not _puede_ver_sorteos(request):
        return _sin_permiso(request)

    periodo = _mes(request.POST.get("periodo", ""))
    premios = [request.POST.get(f"premio_{n}", "").strip()[:200] for n in (1, 2, 3)]
    volver = f"{reverse('cuotas:sorteos')}?periodo={periodo:%Y-%m}" if periodo else reverse("cuotas:sorteos")
    if not periodo:
        messages.error(request, "Elegí el mes del sorteo.")
        return redirect(volver)
    if not premios[0]:
        messages.error(request, "Poné al menos el 1.er premio.")
        return redirect(volver)
    if not premios[1] and premios[2]:
        premios[1], premios[2] = premios[2], ""
    se_puede, corte = ya_se_puede_sortear(periodo)
    if not se_puede:
        messages.error(
            request,
            f"Todavía no: se puede pagar a tiempo hasta el {corte:%d/%m}."
            if corte else "Ese mes no tiene cuotas emitidas.",
        )
        return redirect(volver)

    participantes, _ = evaluar(periodo)
    if not participantes:
        messages.error(request, "Nadie pagó al día ese mes: no hay a quién sortear.")
        return redirect(volver)

    urna = repartir_numeros(participantes)
    try:
        with transaction.atomic():
            sorteo = Sorteo.objects.create(
                periodo=periodo,
                premio_1=premios[0], premio_2=premios[1], premio_3=premios[2],
                armado_por=request.user,
            )
            Participacion.objects.bulk_create(
                Participacion(sorteo=sorteo, alumno=p["jugador"], chances=p["chances"], pago_el=p["pago_el"])
                for p in participantes
            )
            NumeroSorteo.objects.bulk_create(
                NumeroSorteo(sorteo=sorteo, numero=n, alumno=a) for n, a in enumerate(urna)
            )
    except IntegrityError:
        sorteo = Sorteo.objects.get(periodo=periodo)
        messages.info(request, "Ese mes ya se armó recién. Esta es la lista.")
        return redirect("cuotas:sorteo", pk=sorteo.pk)

    messages.success(
        request,
        "Lista armada: los números ya están repartidos. Podés publicarla y sortear cuando quieras.",
    )
    return redirect("cuotas:sorteo", pk=sorteo.pk)


def _sorteo_con_todo(pk):
    return get_object_or_404(
        Sorteo.objects.select_related(
            "ganador_1", "ganador_2", "ganador_3", "armado_por", "resuelto_por"
        ),
        pk=pk,
    )


@login_required
def sorteo_detalle(request, pk):
    if not _puede_ver_sorteos(request):
        return _sin_permiso(request)
    sorteo = _sorteo_con_todo(pk)

    if request.method == "POST":  # marcar un premio como entregado
        puesto = request.POST.get("puesto", "")
        premio = next((p for p in sorteo.premios if str(p["puesto"]) == puesto), None)
        if not premio or not premio["ganador"]:
            messages.error(request, "Ese premio todavía no tiene ganador.")
        else:
            fecha = parse_date(request.POST.get("fecha", "") or "") or timezone.localdate()
            setattr(sorteo, f"entregado_{puesto}", fecha)
            sorteo.save(update_fields=[f"entregado_{puesto}"])
            messages.success(request, f"{puesto}.º premio entregado a {premio['ganador']}.")
        return redirect("cuotas:sorteo", pk=sorteo.pk)

    numeros = list(sorteo.numeros.select_related("alumno"))
    por_jugador = {}
    for n in numeros:
        por_jugador.setdefault(n.alumno_id, []).append(n.numero)
    participaciones = list(sorteo.participaciones.select_related("alumno"))
    for p in participaciones:
        p.numeros = por_jugador.get(p.alumno_id, [])

    duenios = {n.numero: n.alumno for n in numeros}
    premios = sorteo.premios
    for p in premios:
        p["whatsapp"] = link_ganador(sorteo, p["ganador"], p["premio"]) if p["ganador"] else ""
    salieron = [
        {"numero": n, "jugador": duenios.get(n), "gano": n in {p["numero"] for p in premios}}
        for n in sorteo.salieron
    ]

    return render(
        request,
        "cuotas/sorteo.html",
        {
            "sorteo": sorteo,
            "premios": premios,
            "participaciones": participaciones,
            "total_chances": sum(p.chances for p in participaciones),
            "numeros": numeros,
            "salieron": salieron,
            "texto_lista": _texto_lista(sorteo, numeros),
            "hoy": timezone.localdate(),
        },
    )


def _texto_lista(sorteo, numeros):
    """La lista para pegar en WhatsApp o Instagram, como se publica siempre."""
    mes = date_format(sorteo.periodo, "F").lower()
    renglones = [
        f"Sorteo de {mes} entre quienes pagaron la cuota al día 🎁🏐",
        "Cuanto antes pagaron, más números tienen.",
        "",
    ]
    renglones += [f"{n.numero:03d}\t{n.alumno.apellido.upper()}\t{n.alumno.nombre.upper()}" for n in numeros]
    renglones += [
        "",
        "Repartimos proporcionalmente los números del 000 al 999, así que hay ganador sí o sí "
        "(si la misma persona sale más de una vez, el premio menor pasa al siguiente número).",
    ]
    return "\n".join(renglones)


@login_required
@require_POST
def sortear_mes(request, pk):
    """Paso 2: la app saca los números ganadores. Una sola vez."""
    if not _puede_ver_sorteos(request):
        return _sin_permiso(request)
    with transaction.atomic():
        sorteo = Sorteo.objects.select_for_update().get(pk=pk)
        if sorteo.resuelto:
            messages.info(request, "Ese sorteo ya se hizo. Este es el resultado.")
            return redirect("cuotas:sorteo", pk=sorteo.pk)

        duenios = {n.numero: n.alumno for n in sorteo.numeros.select_related("alumno")}
        ganadores, salieron = sortear(duenios, len(sorteo.premios))
        sorteo.salieron = salieron
        for puesto, (jugador, numero) in enumerate(ganadores, start=1):
            setattr(sorteo, f"ganador_{puesto}", jugador)
            setattr(sorteo, f"numero_{puesto}", numero)
        sorteo.resuelto_por = request.user
        sorteo.resuelto_en = timezone.now()
        sorteo.save()

    messages.success(request, f"¡Salió el {sorteo.numero_1:03d}! Ganó {sorteo.ganador_1}.")
    return redirect("cuotas:sorteo", pk=sorteo.pk)


def _resumen_anual(anio):
    sorteos_del_anio = list(
        Sorteo.objects.filter(periodo__year=anio)
        .select_related("ganador_1", "ganador_2", "ganador_3")
        .prefetch_related("participaciones")
        .order_by("periodo")
    )
    filas = []
    for s in sorteos_del_anio:
        chances = {p.alumno_id: p.chances for p in s.participaciones.all()}
        premios = s.premios  # se arma una vez: `premios` devuelve una lista nueva cada vez
        for p in premios:
            p["chances"] = chances.get(p["ganador"].pk) if p["ganador"] else None
        filas.append({"sorteo": s, "premios": premios, "participantes": len(chances)})
    ganadas = {}
    for f in filas:
        for p in f["premios"]:
            if p["ganador"]:
                ganadas.setdefault(p["ganador"], []).append(f["sorteo"].periodo)
    return {
        "anio": anio,
        "filas": filas,
        "mas_de_una": sorted(
            ((a, meses) for a, meses in ganadas.items() if len(meses) > 1),
            key=lambda x: (-len(x[1]), x[0].apellido),
        ),
        "premios_entregados": sum(1 for f in filas for p in f["premios"] if p["entregado"]),
        "premios_totales": sum(1 for f in filas for p in f["premios"] if p["ganador"]),
    }


@login_required
def sorteos_anual(request):
    """Fin de año: qué números salieron cada mes y quién ganó."""
    if not _puede_ver_sorteos(request):
        return _sin_permiso(request)
    try:
        anio = int(request.GET.get("anio", "") or timezone.localdate().year)
    except ValueError:
        anio = timezone.localdate().year
    contexto = _resumen_anual(anio)
    contexto["anios"] = sorted({d.year for d in Sorteo.objects.values_list("periodo", flat=True)} | {anio}, reverse=True)

    if request.GET.get("pdf"):
        contexto.update({"CLUB": settings.CLUB, "hoy": timezone.localdate()})
        try:
            return render_pdf("cuotas/pdf_sorteos_anual.html", contexto, f"sorteos-{anio}.pdf")
        except WeasyPrintNoDisponible as exc:
            return HttpResponse(f"<h3>No se pudo generar el PDF</h3><p>{exc}</p>", status=503)
    return render(request, "cuotas/sorteos_anual.html", contexto)
