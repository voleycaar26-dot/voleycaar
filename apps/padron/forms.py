from django import forms
from django.forms import inlineformset_factory

from apps.core.models import Categoria, Temporada

from .models import Alumno, Inscripcion, Tutor


class AlumnoForm(forms.ModelForm):
    class Meta:
        model = Alumno
        fields = [
            "apellido",
            "nombre",
            "dni",
            "fecha_nacimiento",
            "sexo",
            "foto",
            "telefono",
            "email",
            "direccion",
            "localidad",
            "autoriza_imagen",
            "autoriza_viajar",
            "acepta_convivencia",
            "observaciones",
        ]
        widgets = {
            "fecha_nacimiento": forms.DateInput(attrs={"type": "date"}),
            "observaciones": forms.Textarea(attrs={"rows": 2}),
        }


TutorFormSet = inlineformset_factory(
    Alumno,
    Tutor,
    fields=["apellido", "nombre", "vinculo", "dni", "telefono", "email", "es_contacto_principal"],
    extra=1,
    can_delete=True,
)


class InscripcionForm(forms.ModelForm):
    class Meta:
        model = Inscripcion
        fields = ["categoria", "fecha_inscripcion", "compite", "observaciones"]
        widgets = {"fecha_inscripcion": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        temporada = Temporada.vigente()
        qs = Categoria.objects.filter(activa=True).select_related("temporada")
        if temporada:
            qs = qs.filter(temporada=temporada)
        self.fields["categoria"].queryset = qs.order_by("orden", "nombre")


class BajaAlumnoForm(forms.ModelForm):
    class Meta:
        model = Alumno
        fields = ["fecha_baja", "motivo_baja"]
        widgets = {"fecha_baja": forms.DateInput(attrs={"type": "date"})}
        labels = {"motivo_baja": "Motivo"}


class ImportarCSVForm(forms.Form):
    """
    El listado de deportistas va a llegar en Excel o en papel. Cargar ochenta
    jugadores a mano es lo que hace que un sistema muera antes de arrancar, así
    que el importador va antes que el ABM prolijo.
    """

    archivo = forms.FileField(
        label="Archivo CSV",
        help_text="Columnas: apellido, nombre, dni, fecha_nacimiento, telefono, "
        "email, categoria, tutor_nombre, tutor_telefono, tutor_vinculo",
    )
    categoria_por_defecto = forms.ModelChoiceField(
        label="Categoría por defecto",
        queryset=Categoria.objects.none(),
        required=False,
        help_text="Se usa para las filas que no traigan categoría.",
    )
    simular = forms.BooleanField(
        label="Solo simular (no guardar todavía)",
        required=False,
        initial=True,
        help_text="Recomendado la primera vez: muestra qué haría sin tocar la base.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        temporada = Temporada.vigente()
        qs = Categoria.objects.filter(activa=True)
        if temporada:
            qs = qs.filter(temporada=temporada)
        self.fields["categoria_por_defecto"].queryset = qs.order_by("orden", "nombre")
