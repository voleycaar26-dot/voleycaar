"""
Registro al portal y los formularios para subir pagos y aptos.

El registro es abierto: cualquier jugador del padrón crea su cuenta con su
DNI. Para que no alcance con conocer un DNI ajeno se pide también la fecha
de nacimiento (que ya está en la ficha), y los intentos fallidos se limitan
para que no se puedan probar DNIs en masa. El mensaje de error es siempre el
mismo: no dice si el DNI existe o no.
"""

import os

from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache

from apps.cuotas.models import Pago
from apps.padron.models import Alumno
from apps.usuarios.models import Rol, Usuario

INTENTOS_MAXIMOS = 8
VENTANA_SEGUNDOS = 60 * 60
NO_COINCIDE = (
    "El DNI y la fecha de nacimiento no coinciden con ningún jugador activo del "
    "padrón. Revisalos, y si están bien, consultá a la subcomisión."
)

EXTENSIONES = {".jpg", ".jpeg", ".png", ".pdf", ".webp", ".heic"}
TAMANIO_MAXIMO = 8 * 1024 * 1024


def solo_digitos(texto):
    return "".join(c for c in (texto or "") if c.isdigit())


def clave_intentos(ip):
    return f"portal-registro-intentos:{ip}"


def validar_archivo(archivo):
    extension = os.path.splitext(archivo.name)[1].lower()
    if extension not in EXTENSIONES:
        raise forms.ValidationError("Subí una foto (JPG, PNG) o un PDF.")
    if archivo.size > TAMANIO_MAXIMO:
        raise forms.ValidationError("El archivo pesa más de 8 MB. Probá con una foto más chica.")
    return archivo


class RegistroForm(forms.Form):
    dni = forms.CharField(label="DNI del jugador", max_length=15)
    fecha_nacimiento = forms.DateField(
        label="Fecha de nacimiento", widget=forms.DateInput(attrs={"type": "date"})
    )
    email = forms.EmailField(
        label="Correo",
        help_text="Para recuperar la contraseña si te la olvidás. Puede ser el de un adulto de la familia.",
    )
    password1 = forms.CharField(label="Contraseña", widget=forms.PasswordInput, strip=False)
    password2 = forms.CharField(label="Repetí la contraseña", widget=forms.PasswordInput, strip=False)

    def __init__(self, *args, ip="", **kwargs):
        super().__init__(*args, **kwargs)
        self.ip = ip
        self.jugador = None

    def clean(self):
        datos = super().clean()
        if cache.get(clave_intentos(self.ip), 0) >= INTENTOS_MAXIMOS:
            raise forms.ValidationError(
                "Hubo demasiados intentos. Esperá una hora y volvé a probar, o consultá a la subcomisión."
            )
        dni, fecha = solo_digitos(datos.get("dni")), datos.get("fecha_nacimiento")
        if not dni or not fecha:
            return datos

        # Se compara por dígitos: en la ficha puede estar "45.111.222".
        jugador = next(
            (
                a for a in Alumno.objects.filter(fecha_nacimiento=fecha, estado=Alumno.Estado.ACTIVO)
                if solo_digitos(a.dni) == dni
            ),
            None,
        )
        if not jugador:
            cache.set(clave_intentos(self.ip), cache.get(clave_intentos(self.ip), 0) + 1, VENTANA_SEGUNDOS)
            raise forms.ValidationError(NO_COINCIDE)
        if Usuario.objects.filter(jugador=jugador).exists() or Usuario.objects.filter(username=dni).exists():
            raise forms.ValidationError(
                "Este jugador ya tiene una cuenta. Entrá con tu DNI y tu contraseña. "
                "Si no la creaste vos, avisá a la subcomisión para que la dé de baja."
            )

        p1, p2 = datos.get("password1"), datos.get("password2")
        if p1 and p1 != p2:
            self.add_error("password2", "Las contraseñas no coinciden.")
        elif p1:
            provisorio = Usuario(username=dni, first_name=jugador.nombre, last_name=jugador.apellido,
                                 email=datos.get("email", ""))
            try:
                validate_password(p1, user=provisorio)
            except forms.ValidationError as errores:
                self.add_error("password1", errores)
        self.jugador = jugador
        datos["dni"] = dni
        return datos

    def crear_cuenta(self):
        datos = self.cleaned_data
        usuario = Usuario(
            username=datos["dni"],
            first_name=self.jugador.nombre,
            last_name=self.jugador.apellido,
            email=datos.get("email", ""),
            dni=datos["dni"],
            rol=Rol.JUGADOR,
            jugador=self.jugador,
        )
        usuario.set_password(datos["password1"])
        usuario.save()
        cache.delete(clave_intentos(self.ip))
        return usuario


class SubirPagoForm(forms.Form):
    MEDIOS = [(v, e) for v, e in Pago.Medio.choices if v != Pago.Medio.EFECTIVO]

    medio = forms.ChoiceField(label="¿Cómo pagaste?", choices=MEDIOS)
    numero_operacion = forms.CharField(
        label="N° de operación (opcional)", max_length=60, required=False,
        help_text="Figura en el comprobante. Ayuda a tesorería a encontrarlo.",
    )
    archivo = forms.FileField(
        label="Comprobante", validators=[validar_archivo],
        help_text="Captura o PDF de la transferencia o del pago de Mercado Pago.",
    )


class SubirAptoForm(forms.Form):
    archivo = forms.FileField(
        label="Certificado del apto médico", validators=[validar_archivo],
        help_text="Foto o PDF del certificado firmado y sellado por el médico.",
    )
    comentario = forms.CharField(
        label="Comentario (opcional)", max_length=200, required=False,
        widget=forms.TextInput(attrs={"placeholder": "Por ejemplo: es el de la clínica, vence en marzo"}),
    )


class CorreoForm(forms.Form):
    email = forms.EmailField(
        label="Correo",
        help_text="Es al que te llega el link si te olvidás la contraseña.",
    )
