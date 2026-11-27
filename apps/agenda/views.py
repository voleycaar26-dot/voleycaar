"""
El calendario del mes.

Arma una sola lista de cosas que pasan —partidos, eventos y vencimientos— y la
reparte en la grilla del mes. En el celular la grilla se esconde y queda la
agenda en vertical: un mes de 31 casillas en una pantalla de teléfono no se lee.
"""

import calendar
from datetime import date, time

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, UpdateView

from apps.core.models import Vencimiento
from apps.partidos.models import Partido
from apps.partidos.views import categorias_permitidas
from apps.usuarios.mixins import MensajeSinPermisoMixin

from .models import Evento, Recordatorio

DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]


def _mes_pedido(request):
    """El mes viene como ?mes=AAAA-MM. Si no viene o es basura, el actual."""
    hoy = timezone.localdate()
    crudo = request.GET.get("mes", "")
    try:
        anio, mes = crudo.split("-")
        return date(int(anio), int(mes), 1)
    except (ValueError, AttributeError):
        return hoy.replace(day=1)


def _corrido(fecha, meses):
    """Suma o resta meses sin arrastrar el día, que acá siempre es 1."""
    total = fecha.month - 1 + meses
    return date(fecha.year + total // 12, total % 12 + 1, 1)


@login_required
def calendario(request):
    # El calendario quedó adentro del grupo Comisión, así que se cierra también
    # por URL: esconder el link y dejar la vista abierta no es un permiso.
    # Los recordatorios del tablero siguen siendo de todos, eso no cambia.
    if not request.user.puede_ver("calendario"):
        messages.error(request, "El calendario lo maneja la comisión.")
        return redirect("core:tablero")

    primero = _mes_pedido(request)
    ultimo = _corrido(primero, 1)
    hoy = timezone.localdate()
    categorias = categorias_permitidas(request.user)

    cosas = []

    for p in (
        Partido.objects.filter(
            equipo__categoria__in=categorias, fecha__gte=primero, fecha__lt=ultimo
        )
        .select_related("equipo__categoria")
        .order_by("fecha", "hora")
    ):
        cosas.append(
            {
                "fecha": p.fecha,
                "clase": "partido",
                "hora": p.hora,
                "titulo": f"{p.equipo.nombre} vs {p.rival}",
                "detalle": p.get_condicion_display(),
                "url": reverse("partidos:equipo", args=[p.equipo_id]),
            }
        )

    eventos = Evento.objects.filter(fecha__gte=primero, fecha__lt=ultimo).select_related(
        "categoria"
    )
    if request.user.es_profesor:
        # El profe ve lo del club y lo de sus categorías, no reuniones de otra.
        eventos = eventos.filter(
            Q(categoria__isnull=True) | Q(categoria__in=categorias)
        )
    for e in eventos:
        cosas.append(
            {
                "fecha": e.fecha,
                "clase": e.tipo,
                "hora": e.hora_inicio,
                "titulo": e.titulo,
                "detalle": e.categoria.nombre if e.categoria else (e.lugar or ""),
                "url": reverse("agenda:editar", args=[e.pk]),
            }
        )

    # Los vencimientos institucionales son del club: los ve la subcomisión.
    if request.user.puede_ver("institucional"):
        for v in Vencimiento.objects.filter(
            resuelto=False, fecha_vencimiento__gte=primero, fecha_vencimiento__lt=ultimo
        ):
            cosas.append(
                {
                    "fecha": v.fecha_vencimiento,
                    "clase": "vencimiento",
                    "hora": None,
                    "titulo": f"Vence: {v.descripcion}",
                    "detalle": v.get_tipo_display(),
                    "url": reverse("core:vencimiento_editar", args=[v.pk]),
                }
            )

    # Lo que no tiene hora va primero en el día.
    cosas.sort(key=lambda c: (c["fecha"], c["hora"] or time.min))

    por_dia = {}
    for cosa in cosas:
        por_dia.setdefault(cosa["fecha"], []).append(cosa)

    semanas = [
        [
            {
                "fecha": dia,
                "del_mes": dia.month == primero.month,
                "es_hoy": dia == hoy,
                "cosas": por_dia.get(dia, []),
            }
            for dia in semana
        ]
        for semana in calendar.Calendar(firstweekday=0).monthdatescalendar(
            primero.year, primero.month
        )
    ]

    return render(
        request,
        "agenda/calendario.html",
        {
            "primero": primero,
            "titulo_mes": f"{MESES[primero.month - 1]} {primero.year}",
            "dias": DIAS,
            "semanas": semanas,
            "agenda": cosas,
            "mes_anterior": _corrido(primero, -1).strftime("%Y-%m"),
            "mes_siguiente": _corrido(primero, 1).strftime("%Y-%m"),
            "es_mes_actual": primero == hoy.replace(day=1),
        },
    )


class PuedeAgendarMixin(LoginRequiredMixin, MensajeSinPermisoMixin):
    mensaje_sin_permiso = "Los eventos los cargan la subcomisión y los profesores."

    def test_func(self):
        u = self.request.user
        return u.puede_editar("calendario")


CAMPOS = [
    "titulo",
    "tipo",
    "fecha",
    "hora_inicio",
    "hora_fin",
    "lugar",
    "categoria",
    "descripcion",
]


class EventoCreateView(PuedeAgendarMixin, CreateView):
    model = Evento
    template_name = "core/form.html"
    fields = CAMPOS
    extra_context = {"titulo": "Nuevo evento"}

    def get_initial(self):
        inicial = super().get_initial()
        fecha = self.request.GET.get("fecha")
        if fecha:
            inicial["fecha"] = fecha
        return inicial

    def form_valid(self, form):
        form.instance.creado_por = self.request.user
        return super().form_valid(form)

    def get_success_url(self):
        return f"{reverse('agenda:calendario')}?mes={self.object.fecha:%Y-%m}"


class EventoUpdateView(PuedeAgendarMixin, UpdateView):
    model = Evento
    template_name = "core/form.html"
    fields = CAMPOS
    extra_context = {"titulo": "Editar evento"}

    def get_success_url(self):
        return f"{reverse('agenda:calendario')}?mes={self.object.fecha:%Y-%m}"


# --- Recordatorios --------------------------------------------------------
# Se crean y se tildan desde el tablero, sin pantalla propia para el caso
# normal: un recordatorio que exige navegar a otro lado no se carga nunca.


def _puede_recordar(usuario):
    # Los recordatorios del tablero los usan también los profes.
    return usuario.puede_editar("calendario") or usuario.es_profesor


@login_required
@require_POST
def recordatorio_nuevo(request):
    texto = request.POST.get("texto", "").strip()
    if not _puede_recordar(request.user):
        messages.error(request, "Los recordatorios los cargan la subcomisión y los profesores.")
    elif not texto:
        messages.error(request, "Escribí el recordatorio antes de guardarlo.")
    else:
        Recordatorio.objects.create(
            texto=texto[:160],
            fecha=parse_date(request.POST.get("fecha", "") or "") or None,
            creado_por=request.user,
        )
    return redirect(request.POST.get("volver") or "core:tablero")


@login_required
@require_POST
def recordatorio_alternar(request, pk):
    """Tildar y destildar con el mismo botón: tildar de más pasa seguido."""
    recordatorio = get_object_or_404(Recordatorio, pk=pk)
    if not _puede_recordar(request.user):
        messages.error(request, "No tenés permiso para modificar recordatorios.")
    else:
        recordatorio.hecho = not recordatorio.hecho
        recordatorio.save(update_fields=["hecho"])
    return redirect(request.POST.get("volver") or "core:tablero")


@login_required
@require_POST
def recordatorio_borrar(request, pk):
    if not _puede_recordar(request.user):
        messages.error(request, "No tenés permiso para borrar recordatorios.")
    else:
        get_object_or_404(Recordatorio, pk=pk).delete()
    return redirect(request.POST.get("volver") or "core:tablero")


@login_required
def recordatorios(request):
    return render(
        request,
        "agenda/recordatorios.html",
        {
            # No "pendientes": ese nombre es el número de la campanita.
            "recordatorios_pendientes": Recordatorio.objects.filter(hecho=False),
            "hechos": Recordatorio.objects.filter(hecho=True)[:40],
            "puede_editar": _puede_recordar(request.user),
        },
    )
