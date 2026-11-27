"""
Reportes mensuales y anuales.

Este módulo no tiene modelos: lee lo que ya cargaron los demás. Un reporte que
guarda sus propios números es un número que se desactualiza — si mañana se
corrige una asistencia mal tomada, el reporte de marzo tiene que cambiar solo.

Una advertencia que la pantalla también dice: el estado de los aptos médicos es
**a hoy**, no al cierre del mes que se mira. El sistema guarda la ficha vigente,
no una foto de cómo estaba el padrón cada 30 de abril. Para eso habría que
registrar el historial de estados, y no vale la pena hasta que alguien lo pida.
"""

from calendar import monthrange
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.asistencia.models import Asistencia
from apps.core.models import Categoria, Temporada
from apps.cuotas.models import Cuota
from apps.medico.pdf import WeasyPrintNoDisponible, render_pdf
from apps.padron.models import Alumno, Inscripcion

MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]


def _rango(anio, mes):
    """Devuelve (desde, hasta_inclusive) del mes, o del año si mes es None."""
    if mes:
        return date(anio, mes, 1), date(anio, mes, monthrange(anio, mes)[1])
    return date(anio, 1, 1), date(anio, 12, 31)


def _contexto(request):
    """
    Arma los números una sola vez.

    La pantalla y el PDF salen de acá: si el cálculo viviera en cada vista,
    el papel que se lleva a la reunión y lo que se ve online se irían separando
    sin que nadie se dé cuenta.
    """
    hoy = timezone.localdate()
    temporadas = Temporada.objects.order_by("-anio")
    vigente = Temporada.vigente()

    try:
        anio = int(request.GET.get("anio") or (vigente.anio if vigente else hoy.year))
    except ValueError:
        anio = hoy.year
    try:
        mes = int(request.GET.get("mes") or 0) or None
        if mes and not 1 <= mes <= 12:
            mes = None
    except ValueError:
        mes = None

    desde, hasta = _rango(anio, mes)
    temporada = Temporada.objects.filter(anio=anio).first()
    categorias = Categoria.objects.filter(temporada=temporada).order_by("orden", "nombre")

    # --- Participantes de la temporada ------------------------------------
    inscripciones = Inscripcion.objects.filter(categoria__temporada=temporada)
    activas = inscripciones.filter(activa=True)
    jugadores_temporada = Alumno.objects.filter(inscripciones__in=activas).distinct()

    por_categoria = []
    for c in categorias:
        de_la_cat = activas.filter(categoria=c)
        por_categoria.append(
            {
                "categoria": c,
                "inscriptos": de_la_cat.count(),
                "compiten": de_la_cat.filter(compite=True).count(),
            }
        )

    # --- Aptos médicos (a hoy) --------------------------------------------
    medico = {"vigente": 0, "por_vencer": 0, "vencida": 0, "no_apta": 0, "sin_ficha": 0}
    for jugador in jugadores_temporada.prefetch_related("fichas_medicas"):
        medico[jugador.estado_medico] += 1
    total_jugadores = sum(medico.values())
    habilitados = medico["vigente"]

    # --- Asistencia --------------------------------------------------------
    asistencias = Asistencia.objects.filter(
        inscripcion__categoria__temporada=temporada, fecha__gte=desde, fecha__lte=hasta
    )
    resumen_asis = asistencias.aggregate(
        registros=Count("id"),
        presentes=Count("id", filter=Q(estado=Asistencia.Estado.PRESENTE)),
        ausentes=Count("id", filter=Q(estado=Asistencia.Estado.AUSENTE)),
    )
    entrenamientos = (
        asistencias.values("fecha", "inscripcion__categoria").distinct().count()
    )
    registros = resumen_asis["registros"] or 0
    concurrencia = round(resumen_asis["presentes"] * 100 / registros) if registros else None
    promedio_por_entrenamiento = (
        round(resumen_asis["presentes"] / entrenamientos, 1) if entrenamientos else None
    )

    asistencia_por_categoria = []
    for c in categorias:
        de_la_cat = asistencias.filter(inscripcion__categoria=c)
        datos = de_la_cat.aggregate(
            registros=Count("id"),
            presentes=Count("id", filter=Q(estado=Asistencia.Estado.PRESENTE)),
        )
        if not datos["registros"]:
            continue
        asistencia_por_categoria.append(
            {
                "categoria": c,
                "entrenamientos": de_la_cat.values("fecha").distinct().count(),
                "presentes": datos["presentes"],
                "registros": datos["registros"],
                "porcentaje": round(datos["presentes"] * 100 / datos["registros"]),
            }
        )

    # --- Cuotas ------------------------------------------------------------
    cuotas = Cuota.objects.filter(
        inscripcion__categoria__temporada=temporada,
        periodo__gte=desde.replace(day=1),
        periodo__lte=hasta,
    )
    emitido, cobrado = cuotas.totales()
    exento = cuotas.filter(exenta=True).aggregate(n=Sum("monto"))["n"] or Decimal("0")
    a_cobrar = emitido - exento
    cobranza = round(cobrado * 100 / a_cobrar) if a_cobrar else None

    con_deuda = (
        Alumno.objects.filter(
            inscripciones__cuotas__in=Cuota.objects.filter(pk__in=cuotas).vencidas()
        )
        .distinct()
        .count()
    )
    al_dia = total_jugadores - con_deuda

    # --- Desglose mes a mes (solo en el anual) ----------------------------
    meses = []
    if not mes:
        for numero in range(1, 13):
            m_desde, m_hasta = _rango(anio, numero)
            asis_mes = asistencias.filter(fecha__gte=m_desde, fecha__lte=m_hasta).aggregate(
                registros=Count("id"),
                presentes=Count("id", filter=Q(estado=Asistencia.Estado.PRESENTE)),
            )
            m_emitido, m_cobrado = cuotas.filter(periodo=m_desde).totales()
            cuotas_mes = {"emitido": m_emitido, "cobrado": m_cobrado}
            r = asis_mes["registros"] or 0
            if not r and not cuotas_mes["emitido"]:
                continue
            meses.append(
                {
                    "nombre": MESES[numero - 1],
                    "numero": numero,
                    "presentes": asis_mes["presentes"] or 0,
                    "registros": r,
                    "concurrencia": round(asis_mes["presentes"] * 100 / r) if r else None,
                    "emitido": cuotas_mes["emitido"] or Decimal("0"),
                    "cobrado": cuotas_mes["cobrado"] or Decimal("0"),
                }
            )

    return {
            "temporadas": temporadas,
            "temporada": temporada,
            "anio": anio,
            "mes": mes,
            "nombre_mes": MESES[mes - 1] if mes else None,
            "meses_choices": list(enumerate(MESES, start=1)),
            "desde": desde,
            "hasta": hasta,
            "es_anual": mes is None,
            # Participantes
            "inscripciones_activas": activas.count(),
            "jugadores_distintos": total_jugadores,
            "bajas": inscripciones.filter(activa=False).count(),
            "compiten": activas.filter(compite=True).count(),
            "por_categoria": por_categoria,
            # Médico
            "medico": medico,
            "habilitados": habilitados,
            "pct_habilitados": round(habilitados * 100 / total_jugadores) if total_jugadores else None,
            # Asistencia
            "entrenamientos": entrenamientos,
            "presentes": resumen_asis["presentes"] or 0,
            "ausentes": resumen_asis["ausentes"] or 0,
            "concurrencia": concurrencia,
            "promedio_por_entrenamiento": promedio_por_entrenamiento,
            "asistencia_por_categoria": asistencia_por_categoria,
            # Plata
            "ve_plata": request.user.ve_datos_economicos,
            "emitido": emitido,
            "cobrado": cobrado,
            "exento": exento,
            "adeudado": a_cobrar - cobrado,
            "cobranza": cobranza,
            "al_dia": al_dia,
            "con_deuda": con_deuda,
            "pct_al_dia": round(al_dia * 100 / total_jugadores) if total_jugadores else None,
            "meses": meses,
            "hoy": hoy,
            "CLUB": settings.CLUB,
    }


@login_required
def reportes(request):
    if not (request.user.es_subcomision or request.user.es_tesoreria):
        messages.error(request, "Los reportes los ven la subcomisión y tesorería.")
        return redirect("core:tablero")
    return render(request, "reportes/reportes.html", _contexto(request))


@login_required
def reportes_pdf(request):
    """El mismo reporte en papel, para llevar a la reunión de comisión."""
    if not (request.user.es_subcomision or request.user.es_tesoreria):
        messages.error(request, "Los reportes los ven la subcomisión y tesorería.")
        return redirect("core:tablero")

    contexto = _contexto(request)
    periodo = (
        f"{contexto['nombre_mes']}-{contexto['anio']}"
        if contexto["nombre_mes"]
        else str(contexto["anio"])
    )
    try:
        return render_pdf(
            "reportes/pdf.html", contexto, f"reporte-caar-voley-{periodo}.pdf"
        )
    except WeasyPrintNoDisponible as exc:
        return HttpResponse(
            f"<h3>No se pudo generar el PDF</h3><p>{exc}</p>", status=503
        )
