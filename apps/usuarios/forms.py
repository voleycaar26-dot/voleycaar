from django import forms
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.forms import UserChangeForm, UserCreationForm

from .models import Usuario
from .permisos import CLAVES, NADA, NIVELES, SECCIONES, plantilla


class UsuarioCreationForm(UserCreationForm):
    class Meta:
        model = Usuario
        fields = ("username", "email", "first_name", "last_name", "rol")


class UsuarioChangeForm(UserChangeForm):
    class Meta:
        model = Usuario
        fields = ("username", "email", "first_name", "last_name", "rol")


class AltaUsuarioForm(forms.ModelForm):
    """
    Alta y edición de alguien de la comisión: sus datos, su rol (plantilla),
    qué ve y qué edita en cada sección, y una contraseña provisoria que tiene
    que cambiar la primera vez que entra.
    """

    clave_provisoria = forms.CharField(
        label="Contraseña provisoria",
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
        help_text=(
            "Pasásela a la persona. La primera vez que entre, la app le pide elegir una propia."
        ),
    )

    class Meta:
        model = Usuario
        fields = ["first_name", "last_name", "dni", "username", "email", "rol", "cargo", "telefono", "habilitado"]
        labels = {
            "first_name": "Nombre",
            "last_name": "Apellido",
            "email": "Correo",
            "username": "Usuario (con el que entra)",
            "rol": "Rol (tilda los permisos típicos)",
        }
        help_texts = {
            "email": "Para recuperar la contraseña. Si va a entrar con Google, tiene que ser ese correo.",
            "username": "Sin espacios. Por ejemplo: juan.perez",
            "dni": "Solo números, sin puntos.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Las cuentas de jugador se crean solas desde el portal, vinculadas a
        # su ficha. Creadas desde acá quedarían sueltas y no podrían entrar.
        self.fields["rol"].choices = [
            (valor, etiqueta) for valor, etiqueta in self.fields["rol"].choices if valor != "jugador"
        ]
        self.fields["email"].required = False
        self.fields["dni"].required = True
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True
        nuevo = not self.instance.pk
        if nuevo:
            self.fields.pop("habilitado")
            self.fields["clave_provisoria"].required = True
        else:
            self.fields["clave_provisoria"].label = "Nueva contraseña provisoria (opcional)"
            self.fields["clave_provisoria"].help_text = (
                "Solo si se la olvidó: escribí una nueva y pasásela. Va a tener que cambiarla al entrar."
            )

        self.es_admin = bool(self.instance.pk and self.instance.is_superuser)
        actuales = self.instance.permisos if self.instance.pk else plantilla(self.initial.get("rol") or "profesor")
        for clave, nombre, ayuda in ([] if self.es_admin else SECCIONES):
            self.fields[f"perm_{clave}"] = forms.ChoiceField(
                label=nombre, help_text=ayuda, choices=NIVELES,
                initial=(actuales or {}).get(clave, NADA), widget=forms.RadioSelect,
            )

    @property
    def campos_permisos(self):
        return [] if self.es_admin else [self[f"perm_{clave}"] for clave in CLAVES]

    @property
    def campos_datos(self):
        return [self[n] for n in self.fields if not n.startswith("perm_") and n != "clave_provisoria"]

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").lower().strip()
        if not email:
            return ""
        # Un padre de la comisión puede usar el mismo correo en el portal de su hijo.
        qs = Usuario.objects.filter(email__iexact=email).exclude(rol="jugador")
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("Ya hay un usuario con ese correo.")
        return email

    def clean_dni(self):
        """Solo números ("45.111.222" → "45111222"), y sin repetir entre la comisión."""
        dni = "".join(c for c in (self.cleaned_data.get("dni") or "") if c.isdigit())
        if not 6 <= len(dni) <= 9:
            raise forms.ValidationError("Revisá el DNI: tiene que tener entre 6 y 9 números.")
        # Un jugador mayor de edad puede ser además de la comisión: su cuenta
        # del portal tiene el mismo DNI y está bien.
        qs = Usuario.objects.filter(dni=dni).exclude(rol="jugador")
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("Ya hay otra persona de la comisión con ese DNI.")
        return dni

    def clean_clave_provisoria(self):
        clave = self.cleaned_data.get("clave_provisoria", "")
        if clave:
            provisorio = Usuario(
                username=self.cleaned_data.get("username", ""),
                first_name=self.cleaned_data.get("first_name", ""),
                last_name=self.cleaned_data.get("last_name", ""),
            )
            validate_password(clave, user=provisorio)
        return clave

    def save(self, commit=True):
        usuario = super().save(commit=False)
        if not self.es_admin:
            usuario.permisos = {clave: self.cleaned_data[f"perm_{clave}"] for clave in CLAVES}
        clave = self.cleaned_data.get("clave_provisoria")
        if clave:
            usuario.set_password(clave)
            usuario.debe_cambiar_clave = True
        if commit:
            usuario.save()
        return usuario
