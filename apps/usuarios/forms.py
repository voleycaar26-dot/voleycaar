from django import forms
from django.contrib.auth.forms import UserChangeForm, UserCreationForm

from .models import Usuario


class UsuarioCreationForm(UserCreationForm):
    class Meta:
        model = Usuario
        fields = ("username", "email", "first_name", "last_name", "rol")


class UsuarioChangeForm(UserChangeForm):
    class Meta:
        model = Usuario
        fields = ("username", "email", "first_name", "last_name", "rol")


class AltaUsuarioForm(forms.ModelForm):
    """Alta desde la interfaz, sin pasar por el admin."""

    class Meta:
        model = Usuario
        fields = [
            "first_name",
            "last_name",
            "email",
            "username",
            "rol",
            "cargo",
            "telefono",
        ]
        labels = {
            "first_name": "Nombre",
            "last_name": "Apellido",
            "email": "Correo (el mismo de su cuenta de Google)",
            "username": "Usuario",
        }
        help_texts = {
            "email": "Si va a entrar con Google, tiene que ser exactamente ese correo.",
        }

    def clean_email(self):
        email = self.cleaned_data["email"].lower().strip()
        if not email:
            raise forms.ValidationError("El correo es obligatorio para poder entrar con Google.")
        qs = Usuario.objects.filter(email__iexact=email)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("Ya hay un usuario con ese correo.")
        return email
