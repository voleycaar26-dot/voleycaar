"""
Módulo · Agenda

El calendario del club. Junta en un mes tres cosas que hoy viven separadas:

- los **partidos**, que ya se cargan desde el fixture de cada categoría,
- los **vencimientos institucionales**, que ya están en Institucional,
- y los **eventos** de este módulo: reuniones, viajes, torneos, presentaciones.

Solo el evento es un modelo nuevo. Los partidos y los vencimientos se leen de
donde ya están: duplicarlos acá sería tener dos fechas para lo mismo, y en dos
semanas una de las dos estaría mal.
"""

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import Categoria


class Evento(models.Model):
    class Tipo(models.TextChoices):
        REUNION = "reunion", "Reunión"
        ENTRENAMIENTO = "entrenamiento", "Entrenamiento especial"
        TORNEO = "torneo", "Torneo"
        VIAJE = "viaje", "Viaje"
        INSTITUCIONAL = "institucional", "Acto o evento del club"
        OTRO = "otro", "Otro"

    titulo = models.CharField("título", max_length=120)
    tipo = models.CharField("tipo", max_length=20, choices=Tipo.choices, default=Tipo.REUNION)
    fecha = models.DateField("fecha", default=timezone.localdate)
    hora_inicio = models.TimeField("desde", null=True, blank=True)
    hora_fin = models.TimeField("hasta", null=True, blank=True)
    lugar = models.CharField("lugar", max_length=90, blank=True)
    categoria = models.ForeignKey(
        Categoria,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="eventos",
        verbose_name="categoría",
        help_text="Si es de una categoría en particular. En blanco, es de todo el club.",
    )
    descripcion = models.TextField("descripción", blank=True)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="eventos_creados",
        verbose_name="creado por",
    )

    class Meta:
        verbose_name = "evento"
        verbose_name_plural = "eventos"
        ordering = ["fecha", "hora_inicio"]
        indexes = [models.Index(fields=["fecha"])]

    def __str__(self):
        return f"{self.titulo} · {self.fecha:%d/%m/%Y}"

    @property
    def cuenta(self):
        """
        La cuenta corriente del evento: lo que entró, lo que salió y el saldo.

        Se calcula sobre los movimientos de Administración atados a este
        evento. No se guarda un total: un total guardado se desactualiza en
        cuanto alguien corrige un gasto.
        """
        from decimal import Decimal

        from django.db.models import Sum

        totales = self.movimientos.values("tipo").annotate(n=Sum("monto"))
        ingresos = Decimal("0")
        egresos = Decimal("0")
        for fila in totales:
            if fila["tipo"] == "ingreso":
                ingresos = fila["n"] or Decimal("0")
            else:
                egresos = fila["n"] or Decimal("0")
        return {
            "ingresos": ingresos,
            "egresos": egresos,
            "saldo": ingresos - egresos,
            "cantidad": self.movimientos.count(),
        }

    @property
    def horario_texto(self):
        if not self.hora_inicio:
            return ""
        if self.hora_fin:
            return f"{self.hora_inicio:%H:%M}–{self.hora_fin:%H:%M}"
        return f"{self.hora_inicio:%H:%M}"


class Recordatorio(models.Model):
    """
    La lista de "no me olvido de esto" de la subcomisión.

    Es distinto de un `Vencimiento`, que tiene consecuencia institucional y
    papel de por medio, y de un `Evento`, que ocurre a una hora en un lugar.
    Un recordatorio es una tarea: llamar al padre de Martina, comprar vendas,
    pedir presupuesto de camisetas. Nace y muere en el tablero.
    """

    texto = models.CharField("recordatorio", max_length=160)
    fecha = models.DateField(
        "para cuándo",
        null=True,
        blank=True,
        help_text="Opcional. Si se deja vacío, queda sin fecha en la lista.",
    )
    hecho = models.BooleanField("hecho", default=False)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recordatorios",
        verbose_name="creado por",
    )
    creado_en = models.DateTimeField("creado", auto_now_add=True)

    class Meta:
        verbose_name = "recordatorio"
        verbose_name_plural = "recordatorios"
        # Los que tienen fecha primero y por orden; los sueltos al final.
        ordering = [models.F("fecha").asc(nulls_last=True), "-creado_en"]

    def __str__(self):
        return self.texto

    @property
    def vencido(self):
        return bool(self.fecha) and not self.hecho and self.fecha < timezone.localdate()

    @property
    def es_para_hoy(self):
        return self.fecha == timezone.localdate() and not self.hecho
