from django import forms

from .models import FichaMedica


class FichaMedicaForm(forms.ModelForm):
    class Meta:
        model = FichaMedica
        fields = [
            "apto",
            "fecha_emision",
            "fecha_vencimiento",
            "profesional",
            "matricula",
            "obra_social",
            "nro_afiliado",
            "grupo_sanguineo",
            "alergias",
            "medicacion",
            "antecedentes",
            "emergencia_nombre",
            "emergencia_telefono",
            "emergencia_vinculo",
            "archivo_original",
            "observaciones",
        ]
        widgets = {
            "fecha_emision": forms.DateInput(attrs={"type": "date"}),
            "fecha_vencimiento": forms.DateInput(attrs={"type": "date"}),
            "alergias": forms.Textarea(attrs={"rows": 2}),
            "medicacion": forms.Textarea(attrs={"rows": 2}),
            "antecedentes": forms.Textarea(attrs={"rows": 2}),
            "observaciones": forms.Textarea(attrs={"rows": 2}),
        }
        help_texts = {
            "fecha_vencimiento": "Si se deja vacío, se calcula a un año de la emisión.",
        }
