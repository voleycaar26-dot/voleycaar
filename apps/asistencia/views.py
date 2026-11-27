"""
Pantallas de asistencia.

La de tomar asistencia está pensada para un celular, parado al borde de la
cancha: arranca con todas presentes y el profe solo toca a las que faltaron.
Marcar la excepción es mucho más rápido que marcar una por una, y en la
práctica lo normal es que falten dos o tres.
"""

from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.core.models import Categoria, Temporada
from apps.padron.models import Inscripcion

from .models import Asistencia

# Los dos botones de cada fila. La letra sola es para la pantalla del celular,
# donde el nombre completo no entra al lado del apellido del jugador.
ESTADOS_BOTONES = [
    (Asistencia.Estado.PRESENTE.value, "Presente", "P"),
    (Asistencia.Estado.AUSENTE.value, "Ausente", "A"),
]


def categorias_visibles(usuario):
    """Las categorías de la temporada en curso que le corresponden a quien mira."""
    qs = Categoria.objects.filter(activa=True).select_related("temporada", "profesor")
    temporada = Temporada.vigente()
    if temporada:
        qs = qs.filter(temporada=temporada)
    if usuario.es_profesor:
        qs = qs.filter(profesor=usuario)
    return qs.order_by("orden", "nombre")


def puede_tomar(usuario, categoria, seccion="asistencia"):
    """
    Si puede modificar algo de esa categoría en la sección (asistencia o liga):
    hace falta el permiso de editar, y el profesor, además, solo en sus
    categorías.
    """
    if not usuario.puede_editar(seccion):
        return False
    if usuario.es_profesor:
        return categoria.profesor_id == usuario.pk
    return True


def horario_del_dia(categoria, fecha):
    """
    Qué clase es la de ese día. Sale de los horarios cargados de la categoría,
    no de un campo nuevo: si el martes entrena de 19 a 20:30, la asistencia del
    martes es la de esa clase. Devuelve None si ese día no hay entrenamiento
    programado —pasa con los recuperatorios— y la pantalla lo avisa.
    """
    return categoria.horarios.filter(dia=fecha.weekday()).first()


def _fecha_pedida(request):
    """La fecha viene por querystring o por el formulario; si no, hoy."""
    crudo = request.POST.get("fecha") or request.GET.get("fecha")
    return (crudo and parse_date(crudo)) or timezone.localdate()


@login_required
def elegir(request):
    """
    La asistencia dejó de tener pantalla propia: se toma desde la ficha de la
    categoría, que es donde el profe ya está mirando a sus jugadores. Esta URL
    queda para no romper links viejos.
    """
    return redirect("core:categorias")


@login_required
def tomar(request, categoria_pk):
    categoria = get_object_or_404(
        categorias_visibles(request.user).filter(pk=categoria_pk)
    )
    fecha = _fecha_pedida(request)
    editable = puede_tomar(request.user, categoria)

    if fecha > timezone.localdate():
        messages.error(request, "No se puede tomar asistencia de un día que todavía no pasó.")
        return redirect("core:categoria", pk=categoria.pk)

    inscripciones = (
        Inscripcion.objects.filter(categoria=categoria, activa=True)
        .select_related("alumno")
        .prefetch_related("alumno__fichas_medicas")
        .order_by("alumno__apellido", "alumno__nombre")
    )

    if request.method == "POST":
        if not editable:
            messages.error(request, "Solo la subcomisión y el profesor de la categoría toman asistencia.")
            return redirect("core:categoria", pk=categoria.pk)

        validos = {e.value for e in Asistencia.Estado}
        guardadas = 0
        with transaction.atomic():
            for inscripcion in inscripciones:
                estado = request.POST.get(f"estado_{inscripcion.pk}")
                if estado not in validos:
                    continue
                Asistencia.objects.update_or_create(
                    inscripcion=inscripcion,
                    fecha=fecha,
                    defaults={
                        "estado": estado,
                        "nota": request.POST.get(f"nota_{inscripcion.pk}", "").strip()[:140],
                        "registrado_por": request.user,
                    },
                )
                guardadas += 1

        messages.success(
            request,
            f"Asistencia de {categoria.nombre} guardada — {guardadas} "
            f"jugador{'es' if guardadas != 1 else ''} el {fecha:%d/%m/%Y}.",
        )
        return redirect(f"{request.path}?fecha={fecha:%Y-%m-%d}")

    ya_cargadas = {
        a.inscripcion_id: a
        for a in Asistencia.objects.filter(inscripcion__in=inscripciones, fecha=fecha)
    }

    filas = [
        {
            "inscripcion": inscripcion,
            "jugador": inscripcion.alumno,
            # Sin registro previo arranca en Presente: el profe marca solo las
            # que faltaron.
            "estado": (
                ya_cargadas[inscripcion.pk].estado
                if inscripcion.pk in ya_cargadas
                else Asistencia.Estado.PRESENTE
            ),
            "nota": ya_cargadas[inscripcion.pk].nota if inscripcion.pk in ya_cargadas else "",
        }
        for inscripcion in inscripciones
    ]

    return render(
        request,
        "asistencia/tomar.html",
        {
            "categoria": categoria,
            "fecha": fecha,
            "hoy": timezone.localdate(),
            "filas": filas,
            "estados": ESTADOS_BOTONES,
            "editable": editable,
            "ya_estaba": bool(ya_cargadas),
            "horario": horario_del_dia(categoria, fecha),
            "dia_anterior": fecha - timedelta(days=1),
            "dia_siguiente": min(fecha + timedelta(days=1), timezone.localdate()),
            "es_hoy": fecha == timezone.localdate(),
        },
    )


@login_required
def historial(request, categoria_pk):
    """Qué días se tomó y cómo viene cada jugador en la temporada."""
    categoria = get_object_or_404(
        categorias_visibles(request.user).filter(pk=categoria_pk)
    )

    dias = (
        Asistencia.objects.filter(inscripcion__categoria=categoria)
        .values("fecha")
        .annotate(
            presentes=Count("id", filter=Q(estado=Asistencia.Estado.PRESENTE)),
            ausentes=Count("id", filter=Q(estado=Asistencia.Estado.AUSENTE)),
        )
        .order_by("-fecha")[:30]
    )

    jugadores = (
        Inscripcion.objects.filter(categoria=categoria, activa=True)
        .select_related("alumno")
        .annotate(
            total=Count("asistencias"),
            presentes=Count("asistencias", filter=Q(asistencias__estado=Asistencia.Estado.PRESENTE)),
            ausentes=Count("asistencias", filter=Q(asistencias__estado=Asistencia.Estado.AUSENTE)),
        )
        .order_by("alumno__apellido", "alumno__nombre")
    )

    filas = [
        {
            "inscripcion": inscripcion,
            "jugador": inscripcion.alumno,
            "total": inscripcion.total,
            "presentes": inscripcion.presentes,
            "ausentes": inscripcion.ausentes,
            "porcentaje": (
                round(inscripcion.presentes * 100 / inscripcion.total)
                if inscripcion.total
                else None
            ),
        }
        for inscripcion in jugadores
    ]

    return render(
        request,
        "asistencia/historial.html",
        {
            "categoria": categoria,
            "dias": dias,
            "filas": filas,
            "puede_tomar": puede_tomar(request.user, categoria),
        },
    )
