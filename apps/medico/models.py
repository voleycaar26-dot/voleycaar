"""
Módulo 4 · Fichas médicas

Es el punto legal serio del sistema: son datos de salud de menores.

Dos decisiones que conviene entender antes de tocar nada:

1. FichaMedica es ForeignKey a Alumno, no OneToOne. El apto se renueva todos
   los años y el historial sirve — para reclamar, para auditar, y porque
   saber que una lesión se repite tres temporadas seguidas es información.

2. Los campos clínicos (alergias, medicación, antecedentes) solo los ve la
   subcomisión. El profesor ve el semáforo: vigente, por vencer, vencido.
   Eso le alcanza para decidir si el jugador entrena y compite.

Antes de cargar datos: pedile a Carina la ficha que ya armó y ajustá estos
campos a ese formulario. Si el sistema imprime algo distinto a lo que las
familias empezaron a completar, quedan dos formatos conviviendo desde el
primer día.
"""

from datetime import timedelta

from django.conf import settings
from apps.core.almacenamiento import privado
from django.db import models
from django.utils import timezone


class FichaMedica(models.Model):
    class GrupoSanguineo(models.TextChoices):
        A_POS = "A+", "A+"
        A_NEG = "A-", "A-"
        B_POS = "B+", "B+"
        B_NEG = "B-", "B-"
        AB_POS = "AB+", "AB+"
        AB_NEG = "AB-", "AB-"
        O_POS = "0+", "0+"
        O_NEG = "0-", "0-"
        DESCONOCIDO = "ND", "No consignado"

    alumno = models.ForeignKey(
        "padron.Alumno",
        on_delete=models.CASCADE,
        related_name="fichas_medicas",
        verbose_name="jugador",
    )

    # -- Apto deportivo -----------------------------------------------------
    apto = models.BooleanField(
        "apta para la práctica deportiva",
        default=True,
        help_text="Si el profesional no otorga el apto, se desmarca y el jugador no compite.",
    )
    fecha_emision = models.DateField("fecha de emisión", default=timezone.localdate)
    fecha_vencimiento = models.DateField(
        "vence el",
        blank=True,
        null=True,
        help_text="Si se deja vacío, se calcula a un año de la emisión.",
    )
    profesional = models.CharField("profesional que firma", max_length=120, blank=True)
    matricula = models.CharField("matrícula", max_length=40, blank=True)

    # -- Cobertura ----------------------------------------------------------
    obra_social = models.CharField("obra social / prepaga", max_length=120, blank=True)
    nro_afiliado = models.CharField("número de afiliada", max_length=60, blank=True)

    # -- Datos clínicos (acceso restringido) --------------------------------
    grupo_sanguineo = models.CharField(
        "grupo sanguíneo",
        max_length=3,
        choices=GrupoSanguineo.choices,
        default=GrupoSanguineo.DESCONOCIDO,
    )
    alergias = models.TextField("alergias", blank=True)
    medicacion = models.TextField("medicación habitual", blank=True)
    antecedentes = models.TextField("antecedentes a tener en cuenta", blank=True)
    observaciones = models.TextField("observaciones", blank=True)

    # -- Emergencia ---------------------------------------------------------
    emergencia_nombre = models.CharField("contacto de emergencia", max_length=120, blank=True)
    emergencia_telefono = models.CharField("teléfono de emergencia", max_length=30, blank=True)
    emergencia_vinculo = models.CharField("vínculo", max_length=40, blank=True)

    # -- Respaldo -----------------------------------------------------------
    archivo_original = models.FileField(
        "certificado escaneado",
        upload_to="fichas_medicas/",
        storage=privado,
        blank=True,
        null=True,
        help_text="Foto o PDF del certificado firmado por el profesional.",
    )

    cargada_por = models.ForeignKey(
        "usuarios.Usuario",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="fichas_cargadas",
        verbose_name="cargada por",
    )
    creado = models.DateTimeField(auto_now_add=True)
    modificado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "ficha médica"
        verbose_name_plural = "fichas médicas"
        ordering = ["-fecha_emision"]
        get_latest_by = "fecha_emision"

    def __str__(self):
        return f"Ficha de {self.alumno} · {self.fecha_emision:%d/%m/%Y}"

    def save(self, *args, **kwargs):
        if not self.fecha_vencimiento:
            self.fecha_vencimiento = self.fecha_emision + timedelta(
                days=settings.VIGENCIA_APTO_MEDICO_DIAS
            )
        super().save(*args, **kwargs)

    # -- Semáforo -----------------------------------------------------------

    @property
    def dias_restantes(self):
        return (self.fecha_vencimiento - timezone.localdate()).days

    @property
    def estado(self):
        """'no_apta' · 'vencida' · 'por_vencer' · 'vigente'"""
        if not self.apto:
            return "no_apta"
        dias = self.dias_restantes
        if dias < 0:
            return "vencida"
        if dias <= settings.DIAS_AVISO_VENCIMIENTO:
            return "por_vencer"
        return "vigente"

    @property
    def estado_texto(self):
        return {
            "no_apta": "Sin apto",
            "vencida": "Vencida",
            "por_vencer": f"Vence en {self.dias_restantes} días",
            "vigente": "Vigente",
        }[self.estado]

    @property
    def color_estado(self):
        return {
            "no_apta": "danger",
            "vencida": "danger",
            "por_vencer": "warning",
            "vigente": "success",
        }[self.estado]


class AptoEnviado(models.Model):
    """
    Un certificado que el jugador subió desde el portal.

    No es una ficha médica todavía: la subcomisión lo mira, carga la fecha de
    vencimiento y los datos, y recién ahí hay apto. Hasta entonces el jugador
    sigue como estaba (sin apto, o con el que tenía).
    """

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente de revisión"
        APROBADO = "aprobado", "Aprobado"
        RECHAZADO = "rechazado", "Rechazado"

    alumno = models.ForeignKey(
        "padron.Alumno", on_delete=models.CASCADE, related_name="aptos_enviados", verbose_name="jugador"
    )
    archivo = models.FileField("certificado", upload_to="aptos_enviados/", storage=privado)
    comentario = models.CharField("comentario del jugador", max_length=200, blank=True)
    estado = models.CharField("estado", max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    motivo_rechazo = models.CharField("motivo del rechazo", max_length=200, blank=True)
    subido_por = models.ForeignKey(
        "usuarios.Usuario", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="aptos_subidos", verbose_name="subido por",
    )
    subido_en = models.DateTimeField("subido", auto_now_add=True)
    revisado_por = models.ForeignKey(
        "usuarios.Usuario", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="aptos_revisados", verbose_name="revisado por",
    )
    revisado_en = models.DateTimeField("revisado", null=True, blank=True)
    ficha = models.OneToOneField(
        FichaMedica, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="enviado_por_portal", verbose_name="ficha que generó",
    )

    class Meta:
        verbose_name = "apto enviado por el jugador"
        verbose_name_plural = "aptos enviados por jugadores"
        ordering = ["-subido_en"]

    def __str__(self):
        return f"{self.alumno} · {self.subido_en:%d/%m/%Y} · {self.get_estado_display()}"
