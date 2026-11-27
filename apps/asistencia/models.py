"""
Módulo 6 · Asistencia

Cuelga de `Inscripcion`, no de `Alumno`. Un jugador puede entrenar en Sub-17 y
sumar en Mayores: si la asistencia colgara de la persona, "faltó el martes" no
tendría respuesta posible — ¿faltó a cuál de las dos?

Un registro por inscripción y por fecha. La unicidad la garantiza la base, así
que si el profe toca "Guardar" dos veces desde el celular con mala señal no
quedan dos filas contradictorias del mismo entrenamiento.
"""

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.padron.models import Inscripcion


class Asistencia(models.Model):
    class Estado(models.TextChoices):
        # Vino o no vino. Esto es un deporte, no una escuela: acá no se lleva
        # el registro de justificaciones.
        PRESENTE = "presente", "Presente"
        AUSENTE = "ausente", "Ausente"

    inscripcion = models.ForeignKey(
        Inscripcion,
        on_delete=models.CASCADE,
        related_name="asistencias",
        verbose_name="inscripción",
    )
    fecha = models.DateField("fecha", default=timezone.localdate)
    estado = models.CharField(
        "estado",
        max_length=15,
        choices=Estado.choices,
        default=Estado.PRESENTE,
    )
    nota = models.CharField(
        "nota",
        max_length=140,
        blank=True,
        help_text="Opcional. Por ejemplo, el motivo de una falta.",
    )
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="asistencias_tomadas",
        verbose_name="registrado por",
    )
    registrado_en = models.DateTimeField("última modificación", auto_now=True)

    class Meta:
        verbose_name = "asistencia"
        verbose_name_plural = "asistencias"
        ordering = ["-fecha", "inscripcion__alumno__apellido"]
        constraints = [
            models.UniqueConstraint(
                fields=["inscripcion", "fecha"],
                name="una_asistencia_por_inscripcion_y_fecha",
            )
        ]
        indexes = [
            models.Index(fields=["fecha"]),
            models.Index(fields=["inscripcion", "fecha"]),
        ]

    def __str__(self):
        return f"{self.inscripcion.alumno} · {self.fecha:%d/%m/%Y} · {self.get_estado_display()}"
