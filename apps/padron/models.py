"""
Módulo 2 · Padrón de alumnas

El padrón es el eje del sistema, pero no todo cuelga del alumno de la misma
manera. Hay dos grupos:

  Cuelgan de Alumno       datos personales, tutores, autorizaciones y
                          ficha médica. Son de la *persona*: no cambian
                          porque cambie la temporada.

  Cuelgan de Inscripcion  cuotas, asistencia y convocatorias.

El motivo es concreto. Una chica puede jugar en Sub-17 y sumar en Mayores:

  · Cuota → el arancel depende de la categoría. Si en marzo estaba en
    Sub-15 y en julio pasó a Sub-17, el monto cambió. Colgada de Alumno a
    secas, no hay forma de saber qué arancel correspondía cada mes.
  · Asistencia → faltó el martes, ¿a Sub-17 o a Mayores? Sin Inscripción esa
    pregunta no tiene respuesta.
  · Convocatoria → es al plantel de una categoría, no a la persona.

En la pantalla nada de esto se nota: se entra a la ficha de la alumna y se ve
todo junto. La complejidad queda abajo, que es donde tiene que estar.
"""

from datetime import date

from django.db import models
from django.urls import reverse
from django.utils import timezone

from apps.core.models import Categoria, Temporada


class Alumno(models.Model):
    class Estado(models.TextChoices):
        ACTIVO = "activo", "Activa"
        BAJA = "baja", "De baja"

    class Sexo(models.TextChoices):
        FEMENINO = "F", "Femenino"
        MASCULINO = "M", "Masculino"
        OTRO = "X", "Otro"

    # -- Identidad ----------------------------------------------------------
    apellido = models.CharField("apellido", max_length=80)
    nombre = models.CharField("nombre", max_length=80)
    dni = models.CharField("DNI", max_length=15, unique=True)
    fecha_nacimiento = models.DateField("fecha de nacimiento")
    sexo = models.CharField("sexo", max_length=1, choices=Sexo.choices, default=Sexo.FEMENINO)
    foto = models.ImageField("foto", upload_to="alumnas/", blank=True, null=True)

    # -- Contacto -----------------------------------------------------------
    telefono = models.CharField("teléfono", max_length=30, blank=True)
    email = models.EmailField("correo", blank=True)
    direccion = models.CharField("dirección", max_length=150, blank=True)
    localidad = models.CharField("localidad", max_length=80, blank=True, default="Rojas")

    # -- Autorizaciones -----------------------------------------------------
    autoriza_imagen = models.BooleanField(
        "autoriza uso de imagen",
        default=False,
        help_text="Fotos y videos en redes del club. Sin esto, no se publica.",
    )
    autoriza_viajar = models.BooleanField("autoriza a viajar", default=False)
    acepta_convivencia = models.BooleanField(
        "aceptó el código de convivencia",
        default=False,
    )

    # -- Situación ----------------------------------------------------------
    estado = models.CharField(
        "estado", max_length=10, choices=Estado.choices, default=Estado.ACTIVO
    )
    fecha_alta = models.DateField("alta en el club", default=timezone.localdate)
    fecha_baja = models.DateField("fecha de baja", null=True, blank=True)
    motivo_baja = models.CharField("motivo de baja", max_length=200, blank=True)
    observaciones = models.TextField("observaciones", blank=True)

    creado = models.DateTimeField(auto_now_add=True)
    modificado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "alumna"
        verbose_name_plural = "alumnas"
        ordering = ["apellido", "nombre"]
        indexes = [
            models.Index(fields=["apellido", "nombre"]),
            models.Index(fields=["dni"]),
        ]

    def __str__(self):
        return f"{self.apellido}, {self.nombre}"

    def get_absolute_url(self):
        return reverse("padron:detalle", args=[self.pk])

    # -- Datos derivados ----------------------------------------------------

    @property
    def nombre_completo(self):
        return f"{self.nombre} {self.apellido}"

    @property
    def edad(self):
        hoy = timezone.localdate()
        nac = self.fecha_nacimiento
        return hoy.year - nac.year - ((hoy.month, hoy.day) < (nac.month, nac.day))

    @property
    def es_menor(self):
        return self.edad < 18

    @property
    def esta_activa(self):
        return self.estado == self.Estado.ACTIVO

    @property
    def tutor_principal(self):
        return self.tutores.filter(es_contacto_principal=True).first() or self.tutores.first()

    # -- Ficha médica: solo el semáforo -------------------------------------
    # El profesor ve esto y nada más. Los datos clínicos quedan restringidos.

    @property
    def ficha_medica_actual(self):
        return self.fichas_medicas.order_by("-fecha_emision").first()

    @property
    def estado_medico(self):
        """'sin_ficha' · 'vencida' · 'por_vencer' · 'vigente' · 'no_apta'"""
        ficha = self.ficha_medica_actual
        if ficha is None:
            return "sin_ficha"
        return ficha.estado

    @property
    def puede_competir(self):
        """Regla dura: sin apto vigente, no compite."""
        return self.estado_medico == "vigente" and self.esta_activa

    # -- Inscripciones ------------------------------------------------------

    def inscripciones_vigentes(self, temporada=None):
        temporada = temporada or Temporada.vigente()
        qs = self.inscripciones.filter(activa=True).select_related("categoria")
        if temporada:
            qs = qs.filter(categoria__temporada=temporada)
        return qs

    def categorias_texto(self, temporada=None):
        nombres = [i.categoria.nombre for i in self.inscripciones_vigentes(temporada)]
        return " · ".join(nombres) or "Sin categoría"

    # -- Placeholder económico ---------------------------------------------
    # Se completa cuando entre el módulo 5 (cuotas y pagos). Queda declarado
    # para que las plantillas ya lo usen y no haya que tocarlas después.

    @property
    def al_dia(self):
        cuotas = getattr(self, "cuotas", None)
        if cuotas is None:
            return True
        return not cuotas.filter(
            estado__in=["pendiente", "vencida"],
            vencimiento__lt=timezone.localdate(),
        ).exists()


class Tutor(models.Model):
    class Vinculo(models.TextChoices):
        MADRE = "madre", "Madre"
        PADRE = "padre", "Padre"
        TUTOR = "tutor", "Tutor/a"
        OTRO = "otro", "Otro"

    alumno = models.ForeignKey(
        Alumno, on_delete=models.CASCADE, related_name="tutores", verbose_name="alumna"
    )
    apellido = models.CharField("apellido", max_length=80)
    nombre = models.CharField("nombre", max_length=80)
    vinculo = models.CharField("vínculo", max_length=10, choices=Vinculo.choices)
    dni = models.CharField("DNI", max_length=15, blank=True)
    telefono = models.CharField("teléfono", max_length=30)
    email = models.EmailField("correo", blank=True)
    es_contacto_principal = models.BooleanField("contacto principal", default=True)

    class Meta:
        verbose_name = "tutor"
        verbose_name_plural = "tutores"
        ordering = ["-es_contacto_principal", "apellido"]

    def __str__(self):
        return f"{self.nombre} {self.apellido} ({self.get_vinculo_display()})"

    @property
    def telefono_wa(self):
        """Número normalizado para armar el link de WhatsApp."""
        limpio = "".join(c for c in self.telefono if c.isdigit())
        if limpio.startswith("54"):
            return limpio
        if limpio.startswith("0"):
            limpio = limpio[1:]
        return f"549{limpio}"


class Inscripcion(models.Model):
    """
    Alumna + temporada + categoría.

    Es la pieza que hace que el año que viene se pueda crear la Temporada
    2027, reinscribir a las chicas, y que todo 2026 quede intacto y
    consultable. Sin esto, en enero hay que elegir entre borrar el año
    anterior o llenar el sistema de parches.
    """

    alumno = models.ForeignKey(
        Alumno,
        on_delete=models.CASCADE,
        related_name="inscripciones",
        verbose_name="alumna",
    )
    categoria = models.ForeignKey(
        Categoria,
        on_delete=models.PROTECT,
        related_name="inscripciones",
        verbose_name="categoría",
    )
    fecha_inscripcion = models.DateField("fecha de inscripción", default=timezone.localdate)
    activa = models.BooleanField("activa", default=True)
    fecha_baja = models.DateField("baja de la categoría", null=True, blank=True)
    observaciones = models.CharField("observaciones", max_length=200, blank=True)

    class Meta:
        verbose_name = "inscripción"
        verbose_name_plural = "inscripciones"
        ordering = ["-categoria__temporada__anio", "categoria__orden", "alumno__apellido"]
        unique_together = [["alumno", "categoria"]]

    def __str__(self):
        return f"{self.alumno} · {self.categoria}"

    @property
    def temporada(self):
        return self.categoria.temporada
