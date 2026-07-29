from django import forms

from .models import Categoria, Temporada, Vencimiento


class TemporadaForm(forms.ModelForm):
    class Meta:
        model = Temporada
        fields = ["nombre", "anio", "fecha_inicio", "fecha_fin", "activa", "observaciones"]
        widgets = {
            "fecha_inicio": forms.DateInput(attrs={"type": "date"}),
            "fecha_fin": forms.DateInput(attrs={"type": "date"}),
            "observaciones": forms.Textarea(attrs={"rows": 2}),
        }


class CategoriaForm(forms.ModelForm):
    class Meta:
        model = Categoria
        fields = [
            "temporada",
            "nombre",
            "orden",
            "edad_min",
            "edad_max",
            "profesor",
            "arancel_mensual",
            "activa",
        ]


class VencimientoForm(forms.ModelForm):
    class Meta:
        model = Vencimiento
        fields = [
            "tipo",
            "descripcion",
            "entidad",
            "responsable",
            "fecha_vencimiento",
            "archivo",
            "notas",
            "resuelto",
        ]
        widgets = {
            "fecha_vencimiento": forms.DateInput(attrs={"type": "date"}),
            "notas": forms.Textarea(attrs={"rows": 3}),
        }
