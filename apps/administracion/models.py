"""
Módulo · Administración

La caja del club: qué entró y qué salió, mes a mes y en el año.

**Los cobros de cuotas no se cargan acá.** Ya existen como `Pago` en Cobranza,
y este módulo los lee. Cargarlos a mano otra vez daría dos cifras para la misma
plata, y a la tercera semana no coincidirían — que es exactamente el problema
que un sistema contable tiene que evitar.

Entonces acá se carga solo lo que no tiene otro lugar: los **egresos** (arbitrajes,
indumentaria, viajes, insumos) y los **ingresos que no son cuotas** (rifas,
sponsors, subsidios, alquiler de la cancha).

Un movimiento puede atarse a un **evento del calendario** —la rifa del 2 de
septiembre, el viaje al regional— y ahí forma su cuenta corriente: todo lo que
salió y todo lo que entró por esa actividad, con su saldo. El evento es el del
calendario, no uno nuevo: la rifa ya tiene fecha ahí, y tener dos fechas para
la misma rifa termina con una de las dos mal.
"""

from django.conf import settings
from django.db import models
from django.utils import timezone


class Movimiento(models.Model):
    class Tipo(models.TextChoices):
        INGRESO = "ingreso", "Ingreso"
        EGRESO = "egreso", "Egreso"

    class Rubro(models.TextChoices):
        # Egresos
        ARBITRAJE = "arbitraje", "Arbitrajes"
        INDUMENTARIA = "indumentaria", "Indumentaria y material"
        VIAJE = "viaje", "Viajes y traslados"
        MEDICO = "medico", "Insumos médicos"
        FEDERATIVA = "federativa", "Cuota federativa / APV"
        SEGURO = "seguro", "Seguro"
        MANTENIMIENTO = "mantenimiento", "Mantenimiento e instalaciones"
        PROFESORES = "profesores", "Profesores"
        # Ingresos que no son cuotas
        RIFA = "rifa", "Rifas y eventos"
        SPONSOR = "sponsor", "Sponsors y donaciones"
        SUBSIDIO = "subsidio", "Subsidios"
        ALQUILER = "alquiler", "Alquiler de cancha"
        OTRO = "otro", "Otro"

    class Medio(models.TextChoices):
        EFECTIVO = "efectivo", "Efectivo"
        TRANSFERENCIA = "transferencia", "Transferencia"
        MERCADOPAGO = "mercadopago", "Mercado Pago"
        OTRO = "otro", "Otro"

    tipo = models.CharField("tipo", max_length=10, choices=Tipo.choices)
    rubro = models.CharField("rubro", max_length=20, choices=Rubro.choices, default=Rubro.OTRO)
    fecha = models.DateField("fecha", default=timezone.localdate)
    descripcion = models.CharField("descripción", max_length=150)
    monto = models.DecimalField("monto", max_digits=12, decimal_places=2)
    medio = models.CharField(
        "medio", max_length=15, choices=Medio.choices, default=Medio.EFECTIVO
    )
    comprobante = models.CharField(
        "comprobante",
        max_length=60,
        blank=True,
        help_text="Número de factura, recibo u operación. Lo que sirva para encontrarlo después.",
    )
    entidad = models.CharField(
        "a quién / de quién",
        max_length=90,
        blank=True,
        help_text="El proveedor, el árbitro, el sponsor.",
    )
    evento = models.ForeignKey(
        "agenda.Evento",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movimientos",
        verbose_name="evento",
        help_text="Si es plata de una actividad puntual, elegí el evento del calendario.",
    )
    observaciones = models.CharField("observaciones", max_length=200, blank=True)
    cargado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movimientos",
        verbose_name="cargado por",
    )
    cargado_en = models.DateTimeField("cargado", auto_now_add=True)

    class Meta:
        verbose_name = "movimiento"
        verbose_name_plural = "movimientos"
        ordering = ["-fecha", "-cargado_en"]
        indexes = [models.Index(fields=["fecha"]), models.Index(fields=["tipo", "fecha"])]

    def __str__(self):
        signo = "+" if self.tipo == self.Tipo.INGRESO else "−"
        return f"{signo}${self.monto} · {self.descripcion}"

    @property
    def es_ingreso(self):
        return self.tipo == self.Tipo.INGRESO

    @property
    def firmado(self):
        """El monto con signo, para sumar todo junto sin ramificar."""
        return self.monto if self.es_ingreso else -self.monto
