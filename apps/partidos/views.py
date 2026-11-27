"""
Pantallas de la Liga.

El recorrido es: **Liga → equipo → partido**. El equipo se arma eligiendo de la
categoría quiénes compiten y dándole a cada una su número de camiseta; los
partidos se cargan desde el equipo, que es donde el profe ya está parado.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.dateparse import parse_date, parse_time
from django.utils.functional import cached_property
from django.views.generic import ListView

from apps.asistencia.views import categorias_visibles, puede_tomar
from apps.core.models import Categoria, Temporada
from apps.padron.models import Inscripcion

from .models import Equipo, IntegranteEquipo, Partido


def categorias_permitidas(usuario):
    """
    Todas las categorías que puede ver, de cualquier temporada.

    Distinto de `categorias_visibles`, que se queda en la temporada en curso:
    para consultar la liga de 2025 hay que poder salir del año actual.
    """
    qs = Categoria.objects.select_related("temporada", "profesor")
    if usuario.es_profesor:
        qs = qs.filter(profesor=usuario)
    return qs


def equipos_permitidos(usuario):
    return Equipo.objects.filter(categoria__in=categorias_permitidas(usuario)).select_related(
        "categoria__temporada"
    )


class EquipoListView(LoginRequiredMixin, ListView):
    """La liga: los equipos, y lo que hay que resolver de ellos."""

    model = Equipo
    template_name = "partidos/liga.html"
    context_object_name = "equipos"

    def get_queryset(self):
        qs = equipos_permitidos(self.request.user).prefetch_related("integrantes", "partidos")
        if self.categoria:
            qs = qs.filter(categoria=self.categoria)
        elif self.temporada:
            qs = qs.filter(categoria__temporada=self.temporada)
        return qs

    @cached_property
    def categoria(self):
        pk = self.request.GET.get("categoria")
        return categorias_permitidas(self.request.user).filter(pk=pk).first() if pk else None

    @cached_property
    def temporada(self):
        if self.categoria:
            return self.categoria.temporada
        pk = self.request.GET.get("temporada")
        return Temporada.objects.filter(pk=pk).first() if pk else None

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        pendientes = IntegranteEquipo.objects.filter(
            devuelta=False, equipo__in=self.get_queryset()
        ).select_related("equipo__categoria", "inscripcion__alumno")

        ctx.update(
            {
                "sin_devolver": pendientes.order_by("equipo", "numero"),
                "categoria": self.categoria,
                "temporada": self.temporada,
                "categorias": categorias_permitidas(self.request.user).order_by(
                    "-temporada__anio", "orden", "nombre"
                ),
                "puede_armar": self.request.user.es_subcomision
                or self.request.user.es_profesor,
            }
        )
        return ctx


@login_required
def equipo_nuevo(request):
    """Armar un equipo: se elige la categoría y se le pone nombre."""
    categorias = categorias_visibles(request.user)
    if not (request.user.es_subcomision or request.user.es_profesor):
        messages.error(request, "Los equipos los arman la subcomisión y los profesores.")
        return redirect("partidos:liga")

    if request.method == "POST":
        categoria = categorias.filter(pk=request.POST.get("categoria")).first()
        nombre = request.POST.get("nombre", "").strip()
        if not categoria:
            messages.error(request, "Elegí una categoría de las tuyas.")
        elif not nombre:
            messages.error(request, "Poné un nombre para el equipo.")
        elif Equipo.objects.filter(categoria=categoria, nombre=nombre).exists():
            messages.error(request, f"Ya hay un equipo llamado «{nombre}» en {categoria.nombre}.")
        else:
            equipo = Equipo.objects.create(
                categoria=categoria,
                nombre=nombre[:80],
                torneo=request.POST.get("torneo", "").strip()[:90],
            )
            messages.success(request, f"Equipo {equipo.nombre} creado. Ahora elegí quiénes lo integran.")
            return redirect("partidos:plantel", pk=equipo.pk)

    return render(
        request,
        "partidos/equipo_form.html",
        {"categorias": categorias, "sugerencia": Temporada.vigente()},
    )


@login_required
def equipo(request, pk):
    """La ficha del equipo: quiénes lo integran, con qué número, y sus partidos."""
    equipo = get_object_or_404(equipos_permitidos(request.user), pk=pk)
    return render(
        request,
        "partidos/equipo.html",
        {
            "equipo": equipo,
            "integrantes": equipo.integrantes.select_related("inscripcion__alumno").order_by(
                "numero"
            ),
            "partidos": equipo.partidos.all(),
            "editable": puede_tomar(request.user, equipo.categoria),
        },
    )


@login_required
def plantel(request, pk):
    """
    Elegir quiénes integran el equipo y darle a cada una su número.

    Se listan los inscriptos de la categoría que compiten: al que entrena y
    no va a los partidos no se le entrega camiseta.
    """
    equipo = get_object_or_404(equipos_permitidos(request.user), pk=pk)
    editable = puede_tomar(request.user, equipo.categoria)

    inscripciones = (
        Inscripcion.objects.filter(categoria=equipo.categoria, activa=True, compite=True)
        .select_related("alumno")
        .prefetch_related("alumno__fichas_medicas")
        .order_by("alumno__apellido", "alumno__nombre")
    )

    if request.method == "POST":
        if not editable:
            messages.error(request, "Solo la subcomisión y el profesor de la categoría arman el equipo.")
            return redirect("partidos:equipo", pk=equipo.pk)

        usados = {}
        repetidos = []
        con_numero = 0

        with transaction.atomic():
            for inscripcion in inscripciones:
                crudo = request.POST.get(f"numero_{inscripcion.pk}", "").strip()
                if not crudo:
                    # Sin número no integra el equipo: si estaba, sale.
                    IntegranteEquipo.objects.filter(
                        equipo=equipo, inscripcion=inscripcion
                    ).delete()
                    continue
                try:
                    numero = int(crudo)
                except ValueError:
                    continue
                if not 1 <= numero <= 99:
                    continue
                if numero in usados:
                    repetidos.append((numero, inscripcion.alumno))
                    continue
                usados[numero] = inscripcion

                IntegranteEquipo.objects.update_or_create(
                    equipo=equipo,
                    inscripcion=inscripcion,
                    defaults={
                        "numero": numero,
                        "devuelta": bool(request.POST.get(f"devuelta_{inscripcion.pk}")),
                        "observaciones": request.POST.get(f"obs_{inscripcion.pk}", "").strip()[:140],
                        "registrado_por": request.user,
                    },
                )
                con_numero += 1

        if repetidos:
            detalle = ", ".join(f"#{n} ({a})" for n, a in repetidos)
            messages.error(
                request,
                f"Estos números estaban repetidos y no se guardaron: {detalle}. "
                "Dos jugadores no pueden usar el mismo número.",
            )
        messages.success(
            request,
            f"{con_numero} jugador{'es' if con_numero != 1 else ''} en {equipo.nombre}.",
        )
        return redirect("partidos:equipo", pk=equipo.pk)

    ya = {i.inscripcion_id: i for i in equipo.integrantes.all()}
    filas = [
        {
            "inscripcion": inscripcion,
            "jugador": inscripcion.alumno,
            "numero": ya[inscripcion.pk].numero if inscripcion.pk in ya else "",
            "devuelta": ya[inscripcion.pk].devuelta if inscripcion.pk in ya else False,
            "observaciones": ya[inscripcion.pk].observaciones if inscripcion.pk in ya else "",
        }
        for inscripcion in inscripciones
    ]

    return render(
        request,
        "partidos/plantel.html",
        {"equipo": equipo, "filas": filas, "editable": editable},
    )


@login_required
def partido_nuevo(request, pk):
    """Cargar un partido del equipo: fecha, horario y locación."""
    equipo = get_object_or_404(equipos_permitidos(request.user), pk=pk)
    if not puede_tomar(request.user, equipo.categoria):
        messages.error(request, "Los partidos los cargan la subcomisión y el profesor de la categoría.")
        return redirect("partidos:equipo", pk=equipo.pk)

    if request.method == "POST":
        rival = request.POST.get("rival", "").strip()
        fecha = parse_date(request.POST.get("fecha", "") or "")
        condicion = request.POST.get("condicion", Partido.Condicion.LOCAL)
        if not rival or not fecha:
            messages.error(request, "Faltan el rival o la fecha.")
        elif condicion not in Partido.Condicion.values:
            messages.error(request, "La condición del partido no es válida.")
        else:
            partido = Partido.objects.create(
                equipo=equipo,
                rival=rival[:90],
                fecha=fecha,
                hora=parse_time(request.POST.get("hora", "") or "") or None,
                condicion=condicion,
                lugar=request.POST.get("lugar", "").strip()[:90],
                observaciones=request.POST.get("observaciones", "").strip()[:200],
            )
            messages.success(request, f"Partido contra {partido.rival} cargado.")
            return redirect("partidos:equipo", pk=equipo.pk)

    return render(
        request,
        "partidos/partido_form.html",
        {"equipo": equipo, "condiciones": Partido.Condicion.choices},
    )


@login_required
def partido_borrar(request, pk):
    partido = get_object_or_404(
        Partido.objects.filter(equipo__in=equipos_permitidos(request.user)), pk=pk
    )
    if request.method == "POST" and puede_tomar(request.user, partido.equipo.categoria):
        equipo_pk = partido.equipo_id
        partido.delete()
        messages.success(request, "Partido borrado.")
        return redirect("partidos:equipo", pk=equipo_pk)
    return redirect("partidos:liga")


@login_required
def lista(request):
    """La vieja entrada de Partidos ahora es la Liga."""
    return redirect(f"{reverse('partidos:liga')}?{request.GET.urlencode()}")
