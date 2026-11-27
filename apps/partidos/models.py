"""
Módulo · Liga

Tres piezas encadenadas:

    Categoria → Equipo → Partido
                  └── IntegranteEquipo (el jugador y su número)

**El equipo no es la categoría.** De Sub-15 pueden salir doce jugadores al torneo
y quedar seis entrenando: el equipo es el recorte que compite. Por eso los
integrantes se eligen de la categoría en vez de heredarse enteros.

**El número de camiseta vive en el equipo, no en el partido.** Se asigna una
vez y queda: sirve para saber quién tiene la 7 cuando falta una camiseta en
diciembre. Asignarlo partido por partido obligaba a recargar catorce números
cada sábado, y a los tres partidos nadie lo cargaba más.
"""

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.core.models import Categoria
from apps.padron.models import Inscripcion


class Equipo(models.Model):
    categoria = models.ForeignKey(
        Categoria,
        on_delete=models.PROTECT,
        related_name="equipos",
        verbose_name="categoría",
    )
    nombre = models.CharField(
        "nombre",
        max_length=80,
        help_text="Por ejemplo: Sub-15 · Regional APV. Si hay uno solo, alcanza con la categoría.",
    )
    torneo = models.CharField("torneo", max_length=90, blank=True)
    activo = models.BooleanField("activo", default=True)
    observaciones = models.CharField("observaciones", max_length=200, blank=True)
    creado_en = models.DateTimeField("creado", auto_now_add=True)

    class Meta:
        verbose_name = "equipo"
        verbose_name_plural = "equipos"
        ordering = ["categoria__orden", "nombre"]
        constraints = [
            models.UniqueConstraint(
                fields=["categoria", "nombre"], name="un_nombre_de_equipo_por_categoria"
            )
        ]

    def __str__(self):
        return self.nombre

    @property
    def temporada(self):
        return self.categoria.temporada

    @property
    def camisetas_sin_devolver(self):
        return self.integrantes.filter(devuelta=False).count()


class IntegranteEquipo(models.Model):
    equipo = models.ForeignKey(
        Equipo, on_delete=models.CASCADE, related_name="integrantes", verbose_name="equipo"
    )
    inscripcion = models.ForeignKey(
        Inscripcion,
        on_delete=models.CASCADE,
        related_name="equipos",
        verbose_name="inscripción",
    )
    numero = models.PositiveSmallIntegerField(
        "número de camiseta",
        validators=[MinValueValidator(1), MaxValueValidator(99)],
    )
    devuelta = models.BooleanField(
        "camiseta devuelta",
        default=False,
        help_text="Se tilda al cierre, cuando la camiseta vuelve al club.",
    )
    observaciones = models.CharField("observaciones", max_length=140, blank=True)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="camisetas_asignadas",
        verbose_name="asignado por",
    )
    actualizado_en = models.DateTimeField("última modificación", auto_now=True)

    class Meta:
        verbose_name = "integrante"
        verbose_name_plural = "integrantes"
        ordering = ["numero"]
        constraints = [
            # Una jugador una sola vez en el equipo, y un número que no se
            # repite: dos jugadores con la 7 en la misma cancha es planilla mal
            # cargada, y lo encuentra el árbitro antes que nosotros.
            models.UniqueConstraint(
                fields=["equipo", "inscripcion"], name="una_vez_por_equipo"
            ),
            models.UniqueConstraint(fields=["equipo", "numero"], name="un_numero_por_equipo"),
        ]

    def __str__(self):
        return f"#{self.numero} · {self.inscripcion.alumno}"

    @property
    def jugador(self):
        return self.inscripcion.alumno


class Partido(models.Model):
    class Condicion(models.TextChoices):
        LOCAL = "local", "Local"
        VISITANTE = "visitante", "Visitante"
        NEUTRAL = "neutral", "Cancha neutral"

    equipo = models.ForeignKey(
        Equipo, on_delete=models.CASCADE, related_name="partidos", verbose_name="equipo"
    )
    fecha = models.DateField("fecha", default=timezone.localdate)
    hora = models.TimeField("horario", null=True, blank=True)
    rival = models.CharField("rival", max_length=90)
    condicion = models.CharField(
        "condición", max_length=12, choices=Condicion.choices, default=Condicion.LOCAL
    )
    lugar = models.CharField("locación", max_length=90, blank=True)
    observaciones = models.CharField("observaciones", max_length=200, blank=True)

    class Meta:
        verbose_name = "partido"
        verbose_name_plural = "partidos"
        ordering = ["-fecha", "-hora"]
        indexes = [models.Index(fields=["fecha"])]

    def __str__(self):
        return f"{self.equipo} vs {self.rival} · {self.fecha:%d/%m/%Y}"

    @property
    def categoria(self):
        return self.equipo.categoria

    @property
    def temporada(self):
        return self.equipo.categoria.temporada
