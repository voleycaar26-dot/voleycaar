from django.contrib import messages
from django.db import transaction
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.urls import reverse
from django.shortcuts import get_object_or_404, redirect

from apps.padron.models import Alumno
from apps.usuarios.mixins import DatosClinicosMixin

from .forms import FichaMedicaForm
from .models import AptoEnviado, FichaMedica
from .pdf import WeasyPrintNoDisponible, fichas_faltantes_pdf, ficha_medica_pdf


@login_required
def control(request):
    """
    El apto médico dejó de ser un módulo aparte: vive en la ficha de cada
    jugador. Esta URL queda solo para no romper links viejos.
    """
    return redirect(f"{reverse('padron:lista')}?medico=faltante")


@login_required
def aptos_faltantes(request):
    """Una ficha en blanco por cada jugador sin apto vigente, en un solo PDF."""
    jugadores = Alumno.objects.filter(estado=Alumno.Estado.ACTIVO).prefetch_related(
        "fichas_medicas", "tutores"
    )
    if request.user.es_profesor:
        jugadores = jugadores.filter(
            inscripciones__categoria__profesor=request.user,
            inscripciones__activa=True,
        ).distinct()

    faltantes = [a for a in jugadores if a.estado_medico in ("sin_ficha", "vencida", "no_apta")]
    if not faltantes:
        messages.success(request, "No falta ningún apto médico. Están todos al día.")
        return redirect("padron:lista")

    try:
        return fichas_faltantes_pdf(faltantes)
    except WeasyPrintNoDisponible as exc:
        return HttpResponse(f"<h3>No se pudo generar el PDF</h3><p>{exc}</p>", status=503)


@login_required
def cargar_ficha(request, alumno_pk):
    """Alta o renovación del apto médico. Solo subcomisión."""
    jugador = get_object_or_404(Alumno, pk=alumno_pk)

    if not request.user.puede_editar("medico"):
        messages.error(
            request,
            "Los datos clínicos son información sensible de menores y solo los "
            "carga la subcomisión.",
        )
        return redirect(jugador.get_absolute_url())

    # Si viene de un certificado que mandó el jugador desde el portal, se
    # revisa acá mismo: al guardar la ficha queda aprobado y adjunto.
    enviado = None
    # Se llama "apto_enviado" y no "apto": "apto" es la casilla del formulario.
    apto_pk = request.POST.get("apto_enviado") or request.GET.get("apto")
    if apto_pk:
        enviado = AptoEnviado.objects.filter(
            pk=apto_pk, alumno=jugador, estado=AptoEnviado.Estado.PENDIENTE
        ).first()

    if request.method == "POST":
        form = FichaMedicaForm(request.POST, request.FILES)
        if form.is_valid():
            with transaction.atomic():
                ficha = form.save(commit=False)
                ficha.alumno = jugador
                ficha.cargada_por = request.user
                if enviado and not ficha.archivo_original:
                    ficha.archivo_original.name = enviado.archivo.name
                ficha.save()
                if enviado:
                    enviado.estado = AptoEnviado.Estado.APROBADO
                    enviado.revisado_por = request.user
                    enviado.revisado_en = timezone.now()
                    enviado.ficha = ficha
                    enviado.save()
            messages.success(request, f"Ficha médica cargada. Estado: {ficha.estado_texto}.")
            return redirect(jugador.get_absolute_url())
        messages.error(request, "Revisá los datos de la ficha.")
    else:
        anterior = jugador.ficha_medica_actual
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
        {"form": form, "jugador": jugador, "titulo": f"Ficha médica · {jugador}", "enviado": enviado},
    )


@login_required
def descargar_ficha(request, alumno_pk):
    """PDF con los datos cargados."""
    jugador = get_object_or_404(Alumno, pk=alumno_pk)
    ficha = jugador.ficha_medica_actual

    if not request.user.ve_datos_clinicos:
        messages.error(request, "No tenés permiso para descargar datos clínicos.")
        return redirect(jugador.get_absolute_url())

    try:
        return ficha_medica_pdf(jugador, ficha=ficha)
    except WeasyPrintNoDisponible as exc:
        return HttpResponse(f"<h3>No se pudo generar el PDF</h3><p>{exc}</p>", status=503)


@login_required
def ficha_en_blanco(request, alumno_pk):
    """
    PDF en blanco con los datos del jugador ya impresos, para que la familia
    lo lleve al médico. Este es el que más se va a usar.
    """
    jugadores = Alumno.objects.all()
    # Mismo criterio que la ficha: el profe solo ve a las de sus categorías.
    if request.user.es_profesor:
        jugadores = jugadores.filter(
            inscripciones__categoria__profesor=request.user,
            inscripciones__activa=True,
        ).distinct()
    jugador = get_object_or_404(jugadores, pk=alumno_pk)
    try:
        return ficha_medica_pdf(jugador, ficha=None, en_blanco=True)
    except WeasyPrintNoDisponible as exc:
        return HttpResponse(f"<h3>No se pudo generar el PDF</h3><p>{exc}</p>", status=503)


@login_required
def ver_certificado(request, ficha_pk):
    """
    El certificado escaneado, entregado por la app: nunca hay un link
    público al archivo. Solo lo ve la subcomisión.
    """
    ficha = get_object_or_404(FichaMedica.objects.select_related("alumno"), pk=ficha_pk)
    if not request.user.ve_datos_clinicos:
        messages.error(request, "El certificado médico lo ve solo la subcomisión.")
        return redirect(ficha.alumno.get_absolute_url())
    if not ficha.archivo_original:
        messages.error(request, "Esta ficha no tiene el certificado escaneado.")
        return redirect(ficha.alumno.get_absolute_url())
    return _entregar_archivo(ficha.archivo_original, f"certificado-{ficha.alumno.apellido}-{ficha.alumno.nombre}")


def _entregar_archivo(campo, nombre_base):
    import mimetypes
    import os

    try:
        campo.open("rb")
        contenido = campo.read()
    except (FileNotFoundError, OSError):
        return HttpResponse("<h3>No se encontró el archivo.</h3>", status=404)
    finally:
        try:
            campo.close()
        except Exception:
            pass

    tipo = mimetypes.guess_type(campo.name)[0]
    if not tipo:
        # Cloudinary guarda sin extensión: se adivina por los primeros bytes.
        tipo = "application/pdf" if contenido[:4] == b"%PDF" else "image/jpeg"
    extension = os.path.splitext(campo.name)[1] or mimetypes.guess_extension(tipo) or ""
    respuesta = HttpResponse(contenido, content_type=tipo)
    respuesta["Content-Disposition"] = f'inline; filename="{nombre_base.lower().replace(" ", "-")}{extension}"'
    # Que el navegador no lo guarde en caché ni lo indexe nadie.
    respuesta["Cache-Control"] = "private, no-store"
    respuesta["X-Robots-Tag"] = "noindex"
    return respuesta


@login_required
def ver_apto_enviado(request, pk):
    """El certificado que mandó el jugador desde el portal. Solo subcomisión."""
    enviado = get_object_or_404(AptoEnviado.objects.select_related("alumno"), pk=pk)
    if not request.user.ve_datos_clinicos:
        messages.error(request, "El certificado médico lo ve solo la subcomisión.")
        return redirect("core:tablero")
    return _entregar_archivo(enviado.archivo, f"apto-enviado-{enviado.alumno.apellido}-{enviado.alumno.nombre}")


@login_required
@require_POST
def rechazar_apto(request, pk):
    enviado = get_object_or_404(AptoEnviado.objects.select_related("alumno"), pk=pk)
    if not request.user.puede_editar("medico"):
        return redirect("core:tablero")
    motivo = request.POST.get("motivo", "").strip()[:200]
    if not motivo:
        messages.error(request, "Poné el motivo: el jugador lo ve en el portal y así sabe qué mandar.")
    elif enviado.estado == AptoEnviado.Estado.PENDIENTE:
        enviado.estado = AptoEnviado.Estado.RECHAZADO
        enviado.motivo_rechazo = motivo
        enviado.revisado_por = request.user
        enviado.revisado_en = timezone.now()
        enviado.save()
        messages.success(request, "Certificado rechazado. El jugador ve el motivo en el portal.")
    return redirect(enviado.alumno.get_absolute_url())
