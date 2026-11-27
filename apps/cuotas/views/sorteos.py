"""Sorteo mensual entre quienes pagan al día, y su resumen anual."""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.formats import date_format
from django.views.decorators.http import require_POST

from apps.medico.pdf import WeasyPrintNoDisponible, render_pdf

from ..models import Cuota, NumeroSorteo, Participacion, Sorteo
from ..sorteo import evaluar, repartir_numeros, sortear, ya_se_puede_sortear
from ..whatsapp import link_ganador

from ._comun import _mes, _sin_permiso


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
        # No "pendientes": ese nombre es el número de la campanita.
        "meses_pendientes": pendientes,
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
