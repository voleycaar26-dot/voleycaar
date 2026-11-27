"""
Módulo 1 · Usuarios y permisos

Custom User desde el día uno. Cambiar el modelo de usuario después de la
primera migración es un dolor de cabeza enorme, así que ya queda definido
aunque hoy solo agregue el rol y el teléfono.

Roles y qué ve cada uno:

    SUBCOMISION  todo: padrón, plata, actas, configuración
    TESORERIA    todo lo económico, padrón en modo lectura
    PROFESOR     su categoría, asistencia, y el SEMÁFORO del apto médico
                 (vigente / por vencer / vencido). No ve montos ni datos
                 clínicos: son datos de salud de menores.
"""

from django.contrib.auth.models import AbstractUser
from django.db import models


class Rol(models.TextChoices):
    SUBCOMISION = "subcomision", "Subcomisión"
    TESORERIA = "tesoreria", "Tesorería"
    PROFESOR = "profesor", "Profesor/a"
    JUGADOR = "jugador", "Jugador (portal)"


class Usuario(AbstractUser):
    rol = models.CharField(
        "rol",
        max_length=20,
        choices=Rol.choices,
        default=Rol.PROFESOR,
    )
    cargo = models.CharField(
        "cargo en la subcomisión",
        max_length=80,
        blank=True,
        help_text="Presidente, tesorero, vocal, etc. Solo informativo.",
    )
    telefono = models.CharField("teléfono", max_length=30, blank=True)
    dni = models.CharField("DNI", max_length=15, blank=True)
    habilitado = models.BooleanField(
        "habilitado para entrar",
        default=True,
        help_text=(
            "Si se desmarca, la persona no puede iniciar sesión — ni con "
            "usuario y contraseña ni con Google."
        ),
    )
    fecha_alta = models.DateField("fecha de alta", auto_now_add=True)

    # Qué ve y qué edita, sección por sección (ver apps/usuarios/permisos.py).
    permisos = models.JSONField("permisos", default=dict, blank=True)
    # Con contraseña provisoria: al entrar la primera vez tiene que cambiarla.
    debe_cambiar_clave = models.BooleanField("debe cambiar la contraseña", default=False)

    # Solo para el rol jugador: de qué ficha del padrón es esta cuenta. Un
    # jugador tiene una sola cuenta, y una cuenta es de un solo jugador.
    jugador = models.OneToOneField(
        "padron.Alumno",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cuenta_portal",
        verbose_name="jugador del padrón",
    )

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"
        ordering = ["first_name", "last_name"]

    def __str__(self):
        nombre = self.get_full_name().strip()
        return nombre or self.username

    def save(self, *args, **kwargs):
        # Un usuario que se crea sin definir permisos (por ejemplo desde el
        # panel técnico) arranca con los típicos de su rol. Si se definieron
        # en Staff, aunque sea todo "nada", se respetan.
        if not self.permisos and self.rol != Rol.JUGADOR:
            from .permisos import plantilla

            self.permisos = plantilla(self.rol)
        super().save(*args, **kwargs)

    # -- Permisos de negocio ------------------------------------------------
    # Se consultan desde vistas y templates. Concentrarlos acá evita repartir
    # condiciones de permisos por todo el proyecto.

    @property
    def es_subcomision(self):
        return self.rol == Rol.SUBCOMISION or self.is_superuser

    @property
    def es_tesoreria(self):
        return self.rol == Rol.TESORERIA

    @property
    def es_profesor(self):
        # Un superusuario creado con `createsuperuser` queda con el rol por
        # defecto (profesor), y la app lo trataba a la vez como subcomisión y
        # como profe: no veía a los jugadores sin categoría. Superusuario es
        # siempre subcomisión.
        return self.rol == Rol.PROFESOR and not self.is_superuser

    # -- Permisos por sección ----------------------------------------------

    def nivel(self, seccion):
        """'nada', 'ver' o 'editar' para esa sección."""
        from .permisos import EDITAR, NADA

        if self.is_superuser:
            return EDITAR
        if self.rol == Rol.JUGADOR or not self.is_active:
            return NADA
        return (self.permisos or {}).get(seccion, NADA)

    def puede_ver(self, seccion):
        return self.nivel(seccion) in ("ver", "editar")

    def puede_editar(self, seccion):
        return self.nivel(seccion) == "editar"

    @property
    def puede(self):
        from .permisos import Puede

        return Puede(self)

    @property
    def resumen_permisos(self):
        """'Edita: Cobranza, Caja · Ve: Padrón' para la lista de Staff."""
        from .permisos import EDITAR, SECCIONES, VER

        edita = [n for c, n, _ in SECCIONES if self.nivel(c) == EDITAR]
        ve = [n for c, n, _ in SECCIONES if self.nivel(c) == VER]
        partes = []
        if edita:
            partes.append("Edita: " + ", ".join(edita))
        if ve:
            partes.append("Ve: " + ", ".join(ve))
        return " · ".join(partes)

    @property
    def es_duenia(self):
        """La dueña del sistema: maneja usuarios, permisos y ve la actividad."""
        return self.is_superuser

    @property
    def es_jugador(self):
        """Cuenta del portal: ve solo lo suyo y no entra al resto de la app."""
        return self.rol == Rol.JUGADOR and not self.is_superuser

    @property
    def ve_datos_economicos(self):
        """Cuotas, pagos, recibos: según su permiso de Cobranza."""
        return self.puede_ver("cuotas")

    @property
    def ve_datos_clinicos(self):
        """Alergias, medicación, antecedentes: según su permiso de Datos médicos."""
        return self.puede_ver("medico")

    @property
    def edita_padron(self):
        return self.puede_editar("padron")

    @property
    def carga_asistencia(self):
        return self.puede_editar("asistencia")


class Actividad(models.Model):
    """
    Qué hizo cada usuario: cada cambio que guarda, cada descarga de datos
    sensibles, cada ingreso (y los intentos fallidos). Lo ve solo la dueña del
    sistema y no se puede editar ni borrar desde la app.
    """

    class Tipo(models.TextChoices):
        INGRESO = "ingreso", "Entró"
        INGRESO_FALLIDO = "fallido", "Intento de ingreso fallido"
        SALIDA = "salida", "Salió"
        CAMBIO = "cambio", "Cambio"
        DESCARGA = "descarga", "Descarga"
        SIN_PERMISO = "sin_permiso", "Intentó entrar sin permiso"

    cuando = models.DateTimeField("cuándo", auto_now_add=True, db_index=True)
    usuario = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="actividad", verbose_name="usuario",
    )
    # El nombre se guarda aparte: si el usuario se borra, el registro queda.
    quien = models.CharField("quién", max_length=150)
    tipo = models.CharField("tipo", max_length=12, choices=Tipo.choices, db_index=True)
    accion = models.CharField("qué hizo", max_length=200)
    detalle = models.CharField("sobre qué", max_length=250, blank=True)
    ruta = models.CharField("dirección", max_length=250, blank=True)
    ip = models.GenericIPAddressField("IP", null=True, blank=True)

    class Meta:
        verbose_name = "actividad"
        verbose_name_plural = "actividad"
        ordering = ["-cuando"]

    def __str__(self):
        return f"{self.cuando:%d/%m/%Y %H:%M} · {self.quien} · {self.accion}"
