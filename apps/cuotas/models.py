"""
Módulo 5 · Cuotas y pagos

La cuota cuelga de `Inscripcion`, no de `Alumno`. El arancel depende de la
categoría: si en marzo estaba en Sub-15 y en julio pasó a Sub-17, el monto
cambió. Colgada de la persona a secas no hay forma de saber qué arancel
correspondía cada mes.

El **monto se copia** al generar la cuota, no se lee de la categoría al
mostrarla. Cuando en septiembre suba el arancel, las cuotas de marzo tienen que
seguir diciendo lo que se cobró en marzo. Un sistema que recalcula el pasado
cada vez que cambia un precio no sirve para rendir cuentas.

El pago es un modelo aparte porque en un club se paga en partes: la madre trae
la mitad el martes y el resto el sábado. Con un booleano "pagada" esa realidad
no entra, y el que la carga termina anotándolo en un cuaderno.
"""

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q, Sum
from django.utils import timezone

from apps.core.almacenamiento import privado
from apps.padron.models import Inscripcion


class CuotaQuerySet(models.QuerySet):
    def con_saldo(self):
        """Anota lo pagado y lo que falta, para no consultar de a una."""
        return self.annotate(
            _pagado=models.functions.Coalesce(
                Sum("pagos__monto", filter=Q(pagos__anulado_en__isnull=True)),
                Decimal("0"),
                output_field=models.DecimalField(),
            )
        ).annotate(
            _saldo=models.F("monto") - models.F("_pagado"),
        )

    def totales(self):
        """
        Emitido y cobrado de estas cuotas.

        Van en dos consultas a propósito: sumar `monto` y `pagos__monto` en el
        mismo aggregate hace un JOIN con los pagos, y una cuota pagada en dos
        partes cuenta su monto dos veces en lo emitido.
        """
        ids = self.values("pk")
        emitido = Cuota.objects.filter(pk__in=ids).aggregate(n=Sum("monto"))["n"]
        cobrado = Pago.objects.vigentes().filter(cuota__in=ids).aggregate(n=Sum("monto"))["n"]
        return emitido or Decimal("0"), cobrado or Decimal("0")

    def impagas(self):
        return self.con_saldo().filter(exenta=False, _saldo__gt=0)

    def vencidas(self):
        return self.impagas().filter(vencimiento__lt=timezone.localdate())


class Cuota(models.Model):
    inscripcion = models.ForeignKey(
        Inscripcion,
        on_delete=models.CASCADE,
        related_name="cuotas",
        verbose_name="inscripción",
    )
    periodo = models.DateField(
        "período",
        help_text="El mes que se cobra. Siempre se guarda con día 1.",
    )
    monto = models.DecimalField("monto", max_digits=10, decimal_places=2)
    vencimiento = models.DateField("vence")
    exenta = models.BooleanField(
        "exenta",
        default=False,
        help_text="Beca o eximición. No se cobra y no cuenta como deuda.",
    )
    motivo_exencion = models.CharField("motivo de la exención", max_length=140, blank=True)
    observaciones = models.CharField("observaciones", max_length=200, blank=True)
    creada_en = models.DateTimeField("creada", auto_now_add=True)

    objects = CuotaQuerySet.as_manager()

    class Meta:
        verbose_name = "cuota"
        verbose_name_plural = "cuotas"
        ordering = ["-periodo", "inscripcion__alumno__apellido"]
        constraints = [
            models.UniqueConstraint(
                fields=["inscripcion", "periodo"],
                name="una_cuota_por_inscripcion_y_mes",
            )
        ]
        indexes = [models.Index(fields=["periodo"]), models.Index(fields=["vencimiento"])]

    def __str__(self):
        return f"{self.inscripcion.alumno} · {self.periodo:%m/%Y}"

    @property
    def jugador(self):
        return self.inscripcion.alumno

    @property
    def pagado(self):
        # Usa la anotación si la consulta la trajo; si no, la calcula.
        if hasattr(self, "_pagado"):
            return self._pagado
        return self.pagos.vigentes().aggregate(n=Sum("monto"))["n"] or Decimal("0")

    @property
    def saldo(self):
        return self.monto - self.pagado

    @property
    def estado(self):
        """'exenta' · 'pagada' · 'parcial' · 'vencida' · 'pendiente'"""
        if self.exenta:
            return "exenta"
        if self.saldo <= 0:
            return "pagada"
        if self.vencimiento < timezone.localdate():
            return "vencida"
        if self.pagado > 0:
            return "parcial"
        return "pendiente"

    @property
    def estado_texto(self):
        return {
            "exenta": "Exenta",
            "pagada": "Pagada",
            "parcial": "Pago parcial",
            "vencida": "Vencida",
            "pendiente": "Pendiente",
        }[self.estado]

    @property
    def semaforo(self):
        """Reusa las clases del semáforo médico para no inventar otra paleta."""
        return {
            "exenta": "sin_ficha",
            "pagada": "vigente",
            "parcial": "por_vencer",
            "vencida": "vencida",
            "pendiente": "sin_ficha",
        }[self.estado]


class PagoQuerySet(models.QuerySet):
    def vigentes(self):
        """Los que cuentan. Un pago anulado queda guardado pero no suma."""
        return self.filter(anulado_en__isnull=True)


class Pago(models.Model):
    """
    Un pago no se borra: se anula. Es plata del club, y si alguien carga uno
    mal tiene que quedar a la vista quién lo anuló, cuándo y por qué.
    """

    class Medio(models.TextChoices):
        EFECTIVO = "efectivo", "Efectivo"
        TRANSFERENCIA = "transferencia", "Transferencia"
        MERCADOPAGO = "mercadopago", "Mercado Pago"
        OTRO = "otro", "Otro"

    cuota = models.ForeignKey(
        Cuota, on_delete=models.CASCADE, related_name="pagos", verbose_name="cuota"
    )
    fecha = models.DateField("fecha", default=timezone.localdate)
    monto = models.DecimalField("monto", max_digits=10, decimal_places=2)
    medio = models.CharField(
        "medio de pago", max_length=15, choices=Medio.choices, default=Medio.EFECTIVO
    )
    comprobante = models.CharField(
        "comprobante",
        max_length=60,
        blank=True,
        help_text="Número de recibo, de operación o lo que sirva para encontrarlo después.",
    )
    observaciones = models.CharField("observaciones", max_length=200, blank=True)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pagos_registrados",
        verbose_name="registrado por",
    )
    registrado_en = models.DateTimeField("registrado", auto_now_add=True)

    class Origen(models.TextChoices):
        CLUB = "club", "Cobrado por el club"
        PORTAL = "portal", "Cargado por el jugador"

    # El que carga el jugador desde el portal cuenta al instante, pero queda
    # marcado y con el comprobante adjunto para que tesorería lo pueda mirar
    # (y anular si no corresponde).
    origen = models.CharField("origen", max_length=10, choices=Origen.choices, default=Origen.CLUB)
    archivo = models.FileField(
        "comprobante adjunto", upload_to="comprobantes/", storage=privado, blank=True, null=True,
    )
    # Tesorería marca el pago del portal como revisado después de mirar el
    # comprobante contra el banco. Hasta entonces es un aviso en la campanita.
    revisado_en = models.DateTimeField("revisado", null=True, blank=True)
    revisado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="pagos_revisados", verbose_name="revisado por",
    )

    # Los pagos que se cobran juntos (varios meses de una vez) comparten lote,
    # y salen en un mismo recibo.
    lote = models.UUIDField("lote", null=True, blank=True, db_index=True)

    anulado_en = models.DateTimeField("anulado", null=True, blank=True)
    anulado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pagos_anulados",
        verbose_name="anulado por",
    )
    motivo_anulacion = models.CharField("motivo de la anulación", max_length=200, blank=True)

    objects = PagoQuerySet.as_manager()

    class Meta:
        verbose_name = "pago"
        verbose_name_plural = "pagos"
        ordering = ["-fecha", "-registrado_en"]
        indexes = [models.Index(fields=["fecha"])]

    def __str__(self):
        return f"${self.monto} · {self.cuota}"

    @property
    def anulado(self):
        return self.anulado_en is not None

    def del_mismo_recibo(self):
        if self.lote:
            return Pago.objects.filter(lote=self.lote).select_related(
                "cuota__inscripcion__categoria"
            ).order_by("cuota__periodo")
        return Pago.objects.filter(pk=self.pk).select_related("cuota__inscripcion__categoria")


class Recordatorio(models.Model):
    """
    Cada vez que alguien abre el WhatsApp de recordatorio de deuda.

    Sirve para no escribirle tres veces en la semana a la misma familia porque
    lo mandaron dos personas distintas de la comisión sin saberlo.
    """

    alumno = models.ForeignKey(
        "padron.Alumno",
        on_delete=models.CASCADE,
        related_name="recordatorios_deuda",
        verbose_name="jugador",
    )
    deuda = models.DecimalField("deuda al momento", max_digits=10, decimal_places=2)
    enviado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recordatorios_deuda",
        verbose_name="enviado por",
    )
    enviado_en = models.DateTimeField("enviado", auto_now_add=True)

    class Meta:
        verbose_name = "recordatorio de deuda"
        verbose_name_plural = "recordatorios de deuda"
        ordering = ["-enviado_en"]

    def __str__(self):
        return f"{self.alumno} · {self.enviado_en:%d/%m/%Y}"


class Sorteo(models.Model):
    """
    Sorteo mensual entre quienes pagaron al día.

    En dos pasos, y ninguno se puede rehacer:

    1. **Armado.** Cerrado el día 10, los números del 000 al 999 se reparten
       en proporción a las chances de cada una y se mezclan. La lista se
       puede publicar para que cada familia sepa sus números.
    2. **Sorteo.** La app saca números del 000 al 999 al azar. El primero da
       el ganador del 1.er premio, el siguiente la del 2.º, y así. Si sale
       un número de alguien que ya ganó, el premio pasa al siguiente número.

    Con mil números repartidos, siempre hay ganador. Quedan guardados los
    números que salieron, quién sorteó y cuándo: es lo que va al resumen
    anual.
    """

    periodo = models.DateField("mes", unique=True, help_text="Siempre día 1.")
    premio_1 = models.CharField("1.er premio", max_length=200)
    premio_2 = models.CharField("2.º premio", max_length=200, blank=True)
    premio_3 = models.CharField("3.er premio", max_length=200, blank=True)

    participantes = models.ManyToManyField(
        "padron.Alumno",
        through="Participacion",
        related_name="sorteos_participados",
        verbose_name="participantes",
    )
    armado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="sorteos_armados", verbose_name="armado por",
    )
    armado_en = models.DateTimeField("armado", auto_now_add=True)

    # Resultado: se completa una sola vez, al sortear.
    salieron = models.JSONField(
        "números que salieron", default=list, blank=True,
        help_text="En el orden en que salieron, repetidos incluidos.",
    )
    ganador_1 = models.ForeignKey(
        "padron.Alumno", on_delete=models.PROTECT, null=True, blank=True,
        related_name="sorteos_ganados", verbose_name="ganador del 1.er premio",
    )
    ganador_2 = models.ForeignKey(
        "padron.Alumno", on_delete=models.PROTECT, null=True, blank=True,
        related_name="+", verbose_name="ganador del 2.º premio",
    )
    ganador_3 = models.ForeignKey(
        "padron.Alumno", on_delete=models.PROTECT, null=True, blank=True,
        related_name="+", verbose_name="ganador del 3.er premio",
    )
    resuelto_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="sorteos_resueltos", verbose_name="sorteado por",
    )
    resuelto_en = models.DateTimeField("sorteado", null=True, blank=True)
    numero_1 = models.PositiveSmallIntegerField("número ganador del 1.er premio", null=True, blank=True)
    numero_2 = models.PositiveSmallIntegerField("número ganador del 2.º premio", null=True, blank=True)
    numero_3 = models.PositiveSmallIntegerField("número ganador del 3.er premio", null=True, blank=True)

    entregado_1 = models.DateField("1.er premio entregado el", null=True, blank=True)
    entregado_2 = models.DateField("2.º premio entregado el", null=True, blank=True)
    entregado_3 = models.DateField("3.er premio entregado el", null=True, blank=True)

    class Meta:
        verbose_name = "sorteo"
        verbose_name_plural = "sorteos"
        ordering = ["-periodo"]

    def __str__(self):
        return f"Sorteo {self.periodo:%m/%Y}"

    @property
    def resuelto(self):
        return self.resuelto_en is not None

    @property
    def premios(self):
        """Los premios cargados, cada uno con su ganador y número."""
        return [
            {
                "puesto": n,
                "premio": premio,
                "ganador": getattr(self, f"ganador_{n}"),
                "numero": getattr(self, f"numero_{n}"),
                "entregado": getattr(self, f"entregado_{n}"),
            }
            for n, premio in ((1, self.premio_1), (2, self.premio_2), (3, self.premio_3))
            if premio
        ]


class Participacion(models.Model):
    """
    Con cuántas chances entró cada una, guardado en el momento de armar.

    Paga el 1 → 10 chances, el 2 → 9, … el 10 → 1. Los números que le
    tocaron están en `NumeroSorteo`.
    """

    sorteo = models.ForeignKey(Sorteo, on_delete=models.CASCADE, related_name="participaciones")
    alumno = models.ForeignKey("padron.Alumno", on_delete=models.PROTECT, verbose_name="jugador")
    chances = models.PositiveSmallIntegerField("chances")
    pago_el = models.DateField("pagó el")

    class Meta:
        verbose_name = "participación"
        verbose_name_plural = "participaciones"
        ordering = ["-chances", "alumno__apellido", "alumno__nombre"]
        constraints = [
            models.UniqueConstraint(fields=["sorteo", "alumno"], name="una_participacion_por_sorteo")
        ]

    def __str__(self):
        return f"{self.alumno} · {self.chances} chances"


class NumeroSorteo(models.Model):
    """Cada uno de los mil números (000 a 999) y de quién es."""

    sorteo = models.ForeignKey(Sorteo, on_delete=models.CASCADE, related_name="numeros")
    numero = models.PositiveSmallIntegerField("número")
    alumno = models.ForeignKey("padron.Alumno", on_delete=models.PROTECT, verbose_name="jugador")

    class Meta:
        verbose_name = "número del sorteo"
        verbose_name_plural = "números del sorteo"
        ordering = ["numero"]
        constraints = [
            models.UniqueConstraint(fields=["sorteo", "numero"], name="un_duenio_por_numero")
        ]

    def __str__(self):
        return f"{self.numero:03d} · {self.alumno}"
