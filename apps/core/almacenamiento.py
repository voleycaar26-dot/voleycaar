"""
Dónde se guardan los archivos que no pueden ser públicos.

Los certificados médicos (y, más adelante, los comprobantes que suban las
familias) son datos de salud y de plata de menores. Guardados como cualquier
archivo, en Cloudinary quedan en una URL pública: alcanza con que el link
circule por un grupo de WhatsApp para que lo vea cualquiera.

Por eso estos archivos van a un almacenamiento aparte:

- **En Render (Cloudinary):** se suben como `authenticated`. Cloudinary no los
  entrega sin una firma que solo conoce el servidor, y el servidor nunca le
  pasa esa URL al navegador: baja el archivo y lo entrega él, después de
  chequear permisos (ver `apps.medico.views.ver_certificado`).
- **En la compu (sin Cloudinary):** van a la carpeta `privado/`, que no está
  dentro de `media/` y por lo tanto Django no la publica nunca.

Los archivos que se subieron antes de este cambio quedaron públicos. El
comando `python manage.py privatizar_archivos` los pasa a privados; corre
solo en cada deploy (build.sh) y no hace nada con los que ya lo están.
"""

from django.conf import settings
from django.core.files.storage import FileSystemStorage

_clase_cloudinary = None


def _cloudinary_privado():
    """
    La clase se arma recién cuando hace falta: importar `cloudinary_storage`
    sin credenciales de Cloudinary (como en la compu) tira error.
    """
    global _clase_cloudinary
    if _clase_cloudinary:
        return _clase_cloudinary

    import os

    import cloudinary.uploader
    import cloudinary.utils
    import cloudinary_storage.storage as cs
    import requests
    from django.core.files.base import ContentFile

    class CloudinaryPrivado(cs.MediaCloudinaryStorage):
        TIPO = "authenticated"
        # Cloudinary guarda los PDF como "image" y los entrega igual.
        RESOURCE_TYPE = "image"

        def _upload(self, name, content):
            opciones = {
                "use_filename": True,
                "resource_type": self._get_resource_type(name),
                "tags": self.TAG,
                "type": self.TIPO,
            }
            carpeta = os.path.dirname(name)
            if carpeta:
                opciones["folder"] = carpeta
            return cloudinary.uploader.upload(content, **opciones)

        def _get_url(self, name):
            """URL firmada. Solo la usa el servidor para bajar el archivo."""
            name = self._prepend_prefix(name)
            url, _ = cloudinary.utils.cloudinary_url(
                name, type=self.TIPO, sign_url=True, secure=True,
                resource_type=self._get_resource_type(name),
            )
            return url

        def _url_publica_vieja(self, name):
            return super()._get_url(name)

        def _open(self, name, mode="rb"):
            """Baja el archivo privado; si es uno viejo que sigue público, ese."""
            for url in (self._get_url(name), self._url_publica_vieja(name)):
                respuesta = requests.get(url, timeout=20)
                if respuesta.status_code == 200:
                    archivo = ContentFile(respuesta.content)
                    archivo.name = name
                    archivo.mode = mode
                    return archivo
            raise FileNotFoundError(name)

        def exists(self, name):
            return False  # Cloudinary agrega un sufijo propio: nunca pisa otro.

        def delete(self, name):
            r = cloudinary.uploader.destroy(
                name, invalidate=True, resource_type=self._get_resource_type(name), type=self.TIPO
            )
            return r.get("result") == "ok"

        def url(self, name):
            # Nunca se arma un link directo: se entra por la vista con permisos.
            raise NotImplementedError("Los archivos privados se ven desde la app, no por URL.")

    _clase_cloudinary = CloudinaryPrivado
    return CloudinaryPrivado


class CarpetaPrivada(FileSystemStorage):
    """En la compu: fuera de media/, así Django no la sirve nunca."""

    def url(self, name):
        raise NotImplementedError("Los archivos privados se ven desde la app, no por URL.")


def privado():
    """El almacenamiento para datos sensibles, según dónde esté corriendo."""
    if settings.USAR_CLOUDINARY:
        return _cloudinary_privado()()
    return CarpetaPrivada(location=settings.BASE_DIR / "privado")
