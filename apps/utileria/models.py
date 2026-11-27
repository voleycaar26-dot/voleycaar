"""
Módulo · Utilería

Inventario de lo que tiene el club: pelotas, redes, camisetas, conos, botiquín.

Cada fila es un lote, no una unidad. "12 pelotas" no sirve si cinco están
pinchadas: van dos filas, una de 7 en buen estado y otra de 5 para reparar. Es
la diferencia entre saber cuánto hay y saber con cuánto se puede entrenar el
martes.

Lo que se da de baja no se borra: queda con estado BAJA y deja de contar en los
totales. En dos años, cuando haya que justificar una compra, la pregunta va a
ser cuántas pelotas se rompieron en la temporada.
"""

from django.db import models
from django.utils import timezone

from apps.core.models import Categoria


class Articulo(models.Model):
    class Tipo(models.TextChoices):
        PELOTA = "pelota", "Pelotas"
        RED = "red", "Redes y postes"
        INDUMENTARIA = "indumentaria", "Camisetas e indumentaria"
        ENTRENAMIENTO = "entrenamiento", "Material de entrenamiento"
        BOTIQUIN = "botiquin", "Botiquín"
        MOBILIARIO = "mobiliario", "Mobiliario y bolsos"
        OTRO = "otro", "Otros"

    class Estado(models.TextChoices):
        NUEVO = "nuevo", "Nuevo"
        BUENO = "bueno", "Bueno"
        REGULAR = "regular", "Regular"
        REPARAR = "reparar", "Para reparar"
        BAJA = "baja", "De baja"

    nombre = models.CharField(
        "artículo",
        max_length=90,
        help_text="Por ejemplo: Pelota Molten V5M, Camiseta celeste, Red de competencia.",
    )
    tipo = models.CharField("tipo", max_length=20, choices=Tipo.choices, default=Tipo.OTRO)
    cantidad = models.PositiveSmallIntegerField("cantidad", default=1)
    estado = models.CharField(
        "estado", max_length=15, choices=Estado.choices, default=Estado.BUENO
    )
    ubicacion = models.CharField(
        "dónde está",
        max_length=80,
        blank=True,
        help_text="Depósito, bolso de partidos, casa del profe. Lo que no se sabe dónde está, se pierde.",
    )
    categoria = models.ForeignKey(
        Categoria,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="articulos",
        verbose_name="categoría",
        help_text="Si es de una categoría en particular. En blanco, es del club.",
    )
    observaciones = models.CharField("observaciones", max_length=200, blank=True)
    fecha_alta = models.DateField("alta", default=timezone.localdate)
    actualizado_en = models.DateTimeField("última modificación", auto_now=True)

    class Meta:
        verbose_name = "artículo"
        verbose_name_plural = "artículos"
        ordering = ["tipo", "nombre"]
        indexes = [models.Index(fields=["tipo", "estado"])]

    def __str__(self):
        return f"{self.nombre} ({self.cantidad})"

    @property
    def en_uso(self):
        """Lo dado de baja sigue en la lista pero no cuenta como disponible."""
        return self.estado != self.Estado.BAJA

    @property
    def necesita_atencion(self):
        return self.estado in (self.Estado.REPARAR, self.Estado.REGULAR)
