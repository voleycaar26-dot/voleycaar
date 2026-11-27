"""
Copia de seguridad descargable de todos los datos de la app.

Render no garantiza nada en el plan gratis, y una subcomisión que se renueva
cada dos años no puede depender de que alguien se acuerde de cómo entrar al
panel. Con esto, cualquiera de la subcomisión baja un archivo y lo guarda.

El archivo es el formato de `dumpdata` de Django: se restaura con

    python manage.py migrate
    python manage.py loaddata copia-caar-voley-AAAA-MM-DD.json

No incluye los archivos subidos (fotos, certificados escaneados): esos viven
en Cloudinary. Tampoco las claves de Google (allauth), que son secretas y se
vuelven a cargar a mano, ni datos que Django regenera solo (sesiones,
permisos, tipos de contenido).
"""

import io

from django.conf import settings
from django.core.management import call_command

# Todo lo nuestro, en el orden en que se pueden volver a cargar.
APPS = [app.split(".")[-1] for app in settings.LOCAL_APPS]
# De terceros, solo lo que hace falta para reconstruir las cuentas.
EXTRA = ["auth.group", "account.emailaddress", "socialaccount.socialaccount"]


def generar():
    """Devuelve el contenido de la copia (JSON, como texto)."""
    salida = io.StringIO()
    call_command(
        "dumpdata",
        *APPS,
        *EXTRA,
        natural_foreign=True,
        indent=1,
        stdout=salida,
    )
    return salida.getvalue()
