"""
Pasa a privados los certificados médicos que se subieron cuando todavía se
guardaban como archivos públicos.

Es idempotente: corre en cada deploy (build.sh) y con los que ya son privados
no hace nada. Si algo falla con un archivo, lo avisa y sigue con el resto:
un certificado que no se pudo mover no tiene por qué frenar el deploy.
"""

import shutil
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.medico.models import FichaMedica


class Command(BaseCommand):
    help = "Pasa a privados los certificados médicos subidos antes como públicos."

    def handle(self, *args, **options):
        fichas = FichaMedica.objects.exclude(archivo_original="").exclude(archivo_original=None)
        movidos = ya = errores = 0
        for ficha in fichas:
            nombre = ficha.archivo_original.name
            try:
                if settings.USAR_CLOUDINARY:
                    hecho = self._cloudinary(nombre)
                else:
                    hecho = self._carpeta(nombre)
            except Exception as exc:  # noqa: BLE001 — seguir con el resto
                errores += 1
                self.stderr.write(f"  No se pudo con {nombre}: {exc}")
                continue
            if hecho:
                movidos += 1
            else:
                ya += 1
        self.stdout.write(
            f"Certificados médicos: {movidos} pasados a privados, {ya} ya lo estaban"
            + (f", {errores} con error." if errores else ".")
        )

    def _cloudinary(self, nombre):
        import cloudinary.exceptions
        import cloudinary.uploader

        try:
            cloudinary.uploader.rename(
                nombre, nombre, type="upload", to_type="authenticated",
                resource_type="image", invalidate=True,
            )
            return True
        except cloudinary.exceptions.NotFound:
            return False  # no está como público: ya es privado

    def _carpeta(self, nombre):
        viejo = Path(settings.MEDIA_ROOT) / nombre
        nuevo = Path(settings.BASE_DIR) / "privado" / nombre
        if not viejo.exists() or nuevo.exists():
            return False
        nuevo.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(viejo), str(nuevo))
        return True
