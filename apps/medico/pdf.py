"""
Ficha médica descargable.

WeasyPrint sobre un template HTML: para formularios sale mucho más prolijo
que armar el layout a mano con ReportLab, y el día que haya que cambiar un
campo se toca el HTML y listo.

Si WeasyPrint no está instalado (en Windows necesita GTK), la vista avisa
en vez de romper.
"""

from django.conf import settings
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.utils import timezone


class WeasyPrintNoDisponible(Exception):
    pass


def render_pdf(template_name, contexto, nombre_archivo):
    try:
        from weasyprint import HTML
    except (ImportError, OSError) as exc:  # pragma: no cover
        raise WeasyPrintNoDisponible(
            "WeasyPrint no está disponible. En Windows hay que instalar GTK; "
            "en Render ya viene con el buildpack."
        ) from exc

    html = render_to_string(template_name, contexto)
    pdf = HTML(string=html, base_url=str(settings.BASE_DIR)).write_pdf()

    respuesta = HttpResponse(pdf, content_type="application/pdf")
    respuesta["Content-Disposition"] = f'inline; filename="{nombre_archivo}"'
    return respuesta


def ficha_medica_pdf(alumno, ficha=None, en_blanco=False):
    contexto = {
        "alumno": alumno,
        "ficha": ficha,
        "en_blanco": en_blanco,
        "CLUB": settings.CLUB,
        "hoy": timezone.localdate(),
    }
    slug = f"{alumno.apellido}-{alumno.nombre}".lower().replace(" ", "-")
    sufijo = "en-blanco" if en_blanco else "ficha-medica"
    return render_pdf("medico/pdf_ficha.html", contexto, f"{slug}-{sufijo}.pdf")


def fichas_faltantes_pdf(jugadores):
    """
    Un PDF con una ficha en blanco por cada jugador sin apto vigente.

    Es el papel que se reparte en el entrenamiento para que las familias lo
    lleven al médico. Imprimir de a una a doce jugadores es lo que hace que no se
    imprima ninguna.
    """
    contexto = {
        "jugadores": jugadores,
        "en_blanco": True,
        "ficha": None,
        "CLUB": settings.CLUB,
        "hoy": timezone.localdate(),
    }
    return render_pdf(
        "medico/pdf_faltantes.html",
        contexto,
        f"aptos-faltantes-{timezone.localdate():%Y-%m-%d}.pdf",
    )
