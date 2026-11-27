"""
Módulo 2 · Padrón de jugadores

El padrón es el eje del sistema, pero no todo cuelga del alumno de la misma
manera. Hay dos grupos:

  Cuelgan de Alumno       datos personales, tutores, autorizaciones y
                          ficha médica. Son de la *persona*: no cambian
                          porque cambie la temporada.

  Cuelgan de Inscripcion  cuotas, asistencia y convocatorias.

El motivo es concreto. Un jugador puede jugar en Sub-17 y sumar en Mayores:

  · Cuota → el arancel depende de la categoría. Si en marzo estaba en
    Sub-15 y en julio pasó a Sub-17, el monto cambió. Colgada de Alumno a
    secas, no hay forma de saber qué arancel correspondía cada mes.
  · Asistencia → faltó el martes, ¿a Sub-17 o a Mayores? Sin Inscripción esa
    pregunta no tiene respuesta.
  · Convocatoria → es al plantel de una categoría, no a la persona.

En la pantalla nada de esto se nota: se entra a la ficha del jugador y se ve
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
    foto = models.ImageField("foto", upload_to="jugadores/", blank=True, null=True)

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
        verbose_name = "jugador"
        verbose_name_plural = "jugadores"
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

    # -- Checklist de la ficha ---------------------------------------------

    @property
    def adulto_responsable(self):
        """A quién llamar. Es el tutor marcado como principal."""
        return self.tutor_principal

    @property
    def checklist(self):
        """
        Verificación de la ficha, **calculada**. Nunca tildada a mano.

        La edad sale de la fecha de nacimiento y el responsable de los tutores
        cargados. Un tilde que alguien pueda marcar sin que el dato esté es
        justo lo que falla cuando hay que llamar a una madre desde el borde de
        la cancha a las nueve de la noche.

        Con una menor, que falte el adulto responsable es una falta grave; con
        una mayor de edad es deseable pero no obligatorio, y por eso se
        distingue "falta" de "pendiente".
        """
        responsable = self.adulto_responsable
        nombre = ""
        telefono = ""
        if responsable:
            nombre = f"{responsable.nombre} {responsable.apellido}".strip()
            telefono = (responsable.telefono or "").strip()

        def estado(hay):
            if hay:
                return "ok"
            return "falta" if self.es_menor else "pendiente"

        return [
            {
                "etiqueta": "Menor de 18 años",
                "estado": "menor" if self.es_menor else "mayor",
                "valor": f"{'Sí' if self.es_menor else 'No'} · {self.edad} años",
                "wa": "",
            },
            {
                "etiqueta": "Nombre del adulto responsable",
                "estado": estado(nombre),
                "valor": (
                    f"{nombre} · {responsable.get_vinculo_display()}"
                    if nombre
                    else "Sin cargar"
                ),
                "wa": "",
            },
            {
                "etiqueta": "Teléfono del adulto responsable",
                "estado": estado(telefono),
                "valor": telefono or "Sin cargar",
                "wa": responsable.telefono_wa if telefono else "",
            },
        ]

    @property
    def checklist_completo(self):
        return not any(i["estado"] == "falta" for i in self.checklist)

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

    def categorias_en_que_compite(self, temporada=None):
        """En qué categorías está anotada para competir esta temporada."""
        return [i.categoria for i in self.inscripciones_vigentes(temporada) if i.compite]

    @property
    def compite_esta_temporada(self):
        return bool(self.categorias_en_que_compite())

    # -- Económico (módulo 5) ----------------------------------------------

    @property
    def al_dia(self):
        """
        Sin cuotas vencidas impagas. La import va acá adentro a propósito:
        cuotas conoce a padrón, no al revés.
        """
        from apps.cuotas.models import Cuota

        return not Cuota.objects.filter(inscripcion__alumno=self).vencidas().exists()


class Tutor(models.Model):
    class Vinculo(models.TextChoices):
        MADRE = "madre", "Madre"
        PADRE = "padre", "Padre"
        TUTOR = "tutor", "Tutor/a"
        OTRO = "otro", "Otro"

    alumno = models.ForeignKey(
        Alumno, on_delete=models.CASCADE, related_name="tutores", verbose_name="jugador"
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
        """Número normalizado para armar el link de WhatsApp (sin 0 ni 15)."""
        from apps.cuotas.whatsapp import numero_wa

        return numero_wa(self.telefono)


class Inscripcion(models.Model):
    """
    Jugador + temporada + categoría.

    Es la pieza que hace que el año que viene se pueda crear la Temporada
    2027, reinscribir a los jugadores, y que todo 2026 quede intacto y
    consultable. Sin esto, en enero hay que elegir entre borrar el año
    anterior o llenar el sistema de parches.
    """

    alumno = models.ForeignKey(
        Alumno,
        on_delete=models.CASCADE,
        related_name="inscripciones",
        verbose_name="jugador",
    )
    categoria = models.ForeignKey(
        Categoria,
        on_delete=models.PROTECT,
        related_name="inscripciones",
        verbose_name="categoría",
    )
    fecha_inscripcion = models.DateField("fecha de inscripción", default=timezone.localdate)
    activa = models.BooleanField("activa", default=True)
    compite = models.BooleanField(
        "compite en esta temporada",
        default=True,
        help_text=(
            "Si se desmarca, el jugador entrena pero no va a los partidos. "
            "Es una decisión del club; que además tenga el apto médico al día "
            "es un requisito aparte."
        ),
    )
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

    @property
    def habilitado_para_competir(self):
        """
        Las dos condiciones juntas, que son distintas y se confunden seguido:
        el club la anotó para competir, y además tiene el apto médico vigente.
        Falta cualquiera de las dos y el sábado no juega.
        """
        return self.activa and self.compite and self.alumno.puede_competir
