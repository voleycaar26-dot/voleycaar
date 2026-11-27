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

    @property
    def es_jugador(self):
        """Cuenta del portal: ve solo lo suyo y no entra al resto de la app."""
        return self.rol == Rol.JUGADOR and not self.is_superuser

    @property
    def ve_datos_economicos(self):
        """Cuotas, pagos, caja. El profesor queda afuera a propósito."""
        return self.es_subcomision or self.es_tesoreria

    @property
    def ve_datos_clinicos(self):
        """Alergias, medicación, antecedentes. Solo subcomisión."""
        return self.es_subcomision

    @property
    def edita_padron(self):
        return self.es_subcomision

    @property
    def carga_asistencia(self):
        return self.es_subcomision or self.es_profesor
