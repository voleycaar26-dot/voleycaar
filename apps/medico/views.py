from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.generic import ListView

from apps.padron.models import Alumno
from apps.usuarios.mixins import DatosClinicosMixin

from .forms import FichaMedicaForm
from .models import FichaMedica
from .pdf import WeasyPrintNoDisponible, ficha_medica_pdf


class ControlMedicoListView(LoginRequiredMixin, ListView):
    """
    Pantalla de control: quién puede competir y quién no.

    El profesor ve el semáforo de sus categorías. Los datos clínicos no
    aparecen acá para nadie.
    """

    model = Alumno
    template_name = "medico/control.html"
    context_object_name = "alumnas"

    def get_queryset(self):
        qs = Alumno.objects.filter(estado=Alumno.Estado.ACTIVO).prefetch_related(
            "fichas_medicas", "inscripciones__categoria"
        )
        if self.request.user.es_profesor:
            qs = qs.filter(
                inscripciones__categoria__profesor=self.request.user,
                inscripciones__activa=True,
            ).distinct()
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        grupos = {"sin_ficha": [], "vencida": [], "no_apta": [], "por_vencer": [], "vigente": []}
        for alumna in ctx["alumnas"]:
            grupos[alumna.estado_medico].append(alumna)
        ctx["grupos"] = grupos
        ctx["bloqueadas"] = (
            grupos["sin_ficha"] + grupos["vencida"] + grupos["no_apta"]
        )
        return ctx


def cargar_ficha(request, alumno_pk):
    """Alta o renovación del apto médico. Solo subcomisión."""
    alumna = get_object_or_404(Alumno, pk=alumno_pk)

    if not request.user.ve_datos_clinicos:
        messages.error(
            request,
            "Los datos clínicos son información sensible de menores y solo los "
            "carga la subcomisión.",
        )
        return redirect(alumna.get_absolute_url())

    if request.method == "POST":
        form = FichaMedicaForm(request.POST, request.FILES)
        if form.is_valid():
            ficha = form.save(commit=False)
            ficha.alumno = alumna
            ficha.cargada_por = request.user
            ficha.save()
            messages.success(request, f"Ficha médica cargada. Estado: {ficha.estado_texto}.")
            return redirect(alumna.get_absolute_url())
        messages.error(request, "Revisá los datos de la ficha.")
    else:
        anterior = alumna.ficha_medica_actual
        inicial = {}
        if anterior:
            inicial = {
                "obra_social": anterior.obra_social,
                "nro_afiliado": anterior.nro_afiliado,
                "grupo_sanguineo": anterior.grupo_sanguineo,
                "alergias": anterior.alergias,
                "medicacion": anterior.medicacion,
                "antecedentes": anterior.antecedentes,
                "emergencia_nombre": anterior.emergencia_nombre,
                "emergencia_telefono": anterior.emergencia_telefono,
                "emergencia_vinculo": anterior.emergencia_vinculo,
            }
        form = FichaMedicaForm(initial=inicial)

    from django.shortcuts import render

    return render(
        request,
        "medico/form.html",
        {"form": form, "alumna": alumna, "titulo": f"Ficha médica · {alumna}"},
    )


def descargar_ficha(request, alumno_pk):
    """PDF con los datos cargados."""
    alumna = get_object_or_404(Alumno, pk=alumno_pk)
    ficha = alumna.ficha_medica_actual

    if not request.user.ve_datos_clinicos:
        messages.error(request, "No tenés permiso para descargar datos clínicos.")
        return redirect(alumna.get_absolute_url())

    try:
        return ficha_medica_pdf(alumna, ficha=ficha)
    except WeasyPrintNoDisponible as exc:
        return HttpResponse(f"<h3>No se pudo generar el PDF</h3><p>{exc}</p>", status=503)


def ficha_en_blanco(request, alumno_pk):
    """
    PDF en blanco con los datos de la alumna ya impresos, para que la familia
    lo lleve al médico. Este es el que más se va a usar.
    """
    alumna = get_object_or_404(Alumno, pk=alumno_pk)
    try:
        return ficha_medica_pdf(alumna, ficha=None, en_blanco=True)
    except WeasyPrintNoDisponible as exc:
        return HttpResponse(f"<h3>No se pudo generar el PDF</h3><p>{exc}</p>", status=503)
