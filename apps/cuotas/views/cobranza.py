"""El listado de Cobranza y la emisión de las cuotas del mes."""

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.generic import ListView

from apps.core.models import Categoria, Temporada
from apps.padron.models import Inscripcion
from apps.usuarios.mixins import DatosEconomicosMixin

from ..models import Cuota, Pago
from ..whatsapp import link_recordatorio

from ._comun import _mes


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

        origen = self.request.GET.get("origen")
        if origen in ("portal", "sin_revisar"):
            filtro = {"pagos__origen": Pago.Origen.PORTAL, "pagos__anulado_en__isnull": True}
            if origen == "sin_revisar":
                filtro["pagos__revisado_en__isnull"] = True
            qs = qs.filter(**filtro).distinct()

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
                "filtro_origen": self.request.GET.get("origen", ""),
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
