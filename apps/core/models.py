"""
Módulo 3 · Temporadas y categorías

Van en la primera migración junto con el padrón, aunque las pantallas se
construyan después. El motivo es de datos, no de pantallas: una alumna no
existe suelta en el sistema, existe *inscripta en una temporada y una
categoría*. Si el padrón se carga primero y esto se agrega después, hay que
migrar ochenta filas sin saber a qué temporada pertenecen.
"""

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class Temporada(models.Model):
    nombre = models.CharField("nombre", max_length=50, help_text="Por ejemplo: Temporada 2026")
    anio = models.PositiveIntegerField("año", unique=True)
    fecha_inicio = models.DateField("inicio")
    fecha_fin = models.DateField("cierre")
    activa = models.BooleanField(
        "es la temporada en curso",
        default=False,
        help_text="Solo una puede estar activa. Es la que se abre por defecto.",
    )
    cerrada = models.BooleanField(
        "cerrada",
        default=False,
        help_text="Una temporada cerrada queda de solo lectura.",
    )
    observaciones = models.TextField("observaciones", blank=True)

    class Meta:
        verbose_name = "temporada"
        verbose_name_plural = "temporadas"
        ordering = ["-anio"]

    def __str__(self):
        return self.nombre

    def clean(self):
        if self.fecha_fin and self.fecha_inicio and self.fecha_fin < self.fecha_inicio:
            raise ValidationError({"fecha_fin": "El cierre no puede ser anterior al inicio."})

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.activa:
            Temporada.objects.exclude(pk=self.pk).update(activa=False)

    @classmethod
    def vigente(cls):
        return cls.objects.filter(activa=True).first() or cls.objects.first()

    @property
    def cantidad_inscriptas(self):
        from apps.padron.models import Inscripcion

        return Inscripcion.objects.filter(categoria__temporada=self, activa=True).count()


class Categoria(models.Model):
    """Sub-13, Sub-15, Mayores... siempre dentro de una temporada."""

    temporada = models.ForeignKey(
        Temporada,
        on_delete=models.CASCADE,
        related_name="categorias",
        verbose_name="temporada",
    )
    nombre = models.CharField("nombre", max_length=50, help_text="Sub-15, Mayores, Escuelita...")
    orden = models.PositiveSmallIntegerField(
        "orden",
        default=0,
        help_text="Para ordenar los listados de menor a mayor.",
    )
    edad_min = models.PositiveSmallIntegerField("edad mínima", null=True, blank=True)
    edad_max = models.PositiveSmallIntegerField("edad máxima", null=True, blank=True)
    profesor = models.ForeignKey(
        "usuarios.Usuario",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="categorias_a_cargo",
        verbose_name="profesor/a a cargo",
    )
    arancel_mensual = models.DecimalField(
        "arancel mensual",
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text="Valor vigente de la cuota. El histórico se guarda en el módulo de cuotas.",
    )
    activa = models.BooleanField("activa", default=True)

    class Meta:
        verbose_name = "categoría"
        verbose_name_plural = "categorías"
        ordering = ["temporada__anio", "orden", "nombre"]
        unique_together = [["temporada", "nombre"]]

    def __str__(self):
        return f"{self.nombre} · {self.temporada.anio}"

    @property
    def cantidad_inscriptas(self):
        return self.inscripciones.filter(activa=True).count()

    @property
    def horarios_texto(self):
        return " · ".join(str(h) for h in self.horarios.all()) or "Sin horarios cargados"


class Horario(models.Model):
    class Dia(models.IntegerChoices):
        LUNES = 0, "Lunes"
        MARTES = 1, "Martes"
        MIERCOLES = 2, "Miércoles"
        JUEVES = 3, "Jueves"
        VIERNES = 4, "Viernes"
        SABADO = 5, "Sábado"
        DOMINGO = 6, "Domingo"

    categoria = models.ForeignKey(
        Categoria,
        on_delete=models.CASCADE,
        related_name="horarios",
        verbose_name="categoría",
    )
    dia = models.IntegerField("día", choices=Dia.choices)
    hora_inicio = models.TimeField("desde")
    hora_fin = models.TimeField("hasta")
    lugar = models.CharField("lugar", max_length=80, blank=True, default="Estadio")

    class Meta:
        verbose_name = "horario"
        verbose_name_plural = "horarios"
        ordering = ["dia", "hora_inicio"]
        unique_together = [["categoria", "dia", "hora_inicio"]]

    def __str__(self):
        return f"{self.get_dia_display()} {self.hora_inicio:%H:%M}–{self.hora_fin:%H:%M}"


class Vencimiento(models.Model):
    """
    Módulo 13 · Soporte institucional (adelantado a propósito)

    Está acá y no al final porque hoy es el riesgo real: el seguro de la
    actividad está vencido y la competencia arranca el segundo fin de semana
    de agosto. Un apto médico vencido es un problema; una actividad con
    menores y el seguro caído es otra escala de problema.
    """

    class Tipo(models.TextChoices):
        SEGURO = "seguro", "Seguro de la actividad"
        HABILITACION = "habilitacion", "Habilitación / instalaciones"
        FEDERATIVA = "federativa", "Cuota federativa / APV"
        CONTRATO = "contrato", "Contrato de entrenador"
        DOCUMENTO = "documento", "Documento institucional"
        OTRO = "otro", "Otro"

    tipo = models.CharField("tipo", max_length=20, choices=Tipo.choices)
    descripcion = models.CharField("descripción", max_length=150)
    responsable = models.ForeignKey(
        "usuarios.Usuario",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="vencimientos_a_cargo",
        verbose_name="responsable",
    )
    fecha_vencimiento = models.DateField("vence el")
    entidad = models.CharField("entidad / proveedor", max_length=120, blank=True)
    archivo = models.FileField("archivo", upload_to="institucional/", blank=True, null=True)
    notas = models.TextField("notas", blank=True)
    resuelto = models.BooleanField("resuelto / renovado", default=False)

    class Meta:
        verbose_name = "vencimiento institucional"
        verbose_name_plural = "vencimientos institucionales"
        ordering = ["resuelto", "fecha_vencimiento"]

    def __str__(self):
        return f"{self.get_tipo_display()} · {self.descripcion}"

    @property
    def dias_restantes(self):
        return (self.fecha_vencimiento - timezone.localdate()).days

    @property
    def estado(self):
        from django.conf import settings

        if self.resuelto:
            return "resuelto"
        dias = self.dias_restantes
        if dias < 0:
            return "vencido"
        if dias <= settings.DIAS_AVISO_VENCIMIENTO:
            return "por_vencer"
        return "vigente"
