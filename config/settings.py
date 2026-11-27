"""
Configuración de Django — Sistema de Gestión
Subcomisión de Vóley · Club Atlético Argentino de Rojas
"""

import os
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")

# ---------------------------------------------------------------------------
# Seguridad
# ---------------------------------------------------------------------------

SECRET_KEY = os.getenv("SECRET_KEY", "dev-inseguro-cambiar-en-produccion")

DEBUG = os.getenv("DEBUG", "True").lower() == "true"

# Render publica el dominio del servicio en RENDER_EXTERNAL_HOSTNAME. Se usa
# solo si no vino ALLOWED_HOSTS: así el deploy anda sin configurar nada a mano,
# pero en producción nunca queda el comodín "*" por un olvido.
HOST_RENDER = os.getenv("RENDER_EXTERNAL_HOSTNAME", "")

ALLOWED_HOSTS = [h.strip() for h in os.getenv("ALLOWED_HOSTS", "").split(",") if h.strip()]
if not ALLOWED_HOSTS:
    ALLOWED_HOSTS = ["*"] if DEBUG else [h for h in [HOST_RENDER] if h]

CSRF_TRUSTED_ORIGINS = [
    o.strip()
    for o in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",")
    if o.strip()
]
if HOST_RENDER:
    CSRF_TRUSTED_ORIGINS.append(f"https://{HOST_RENDER}")

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True

# ---------------------------------------------------------------------------
# Aplicaciones
# ---------------------------------------------------------------------------

DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "django.contrib.sites",
]

THIRD_PARTY_APPS = [
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
    "widget_tweaks",
]

# Cloudinary es opcional: si no está instalado, los archivos se guardan en
# media/. Así el proyecto arranca sin configurar nada.
try:
    import cloudinary  # noqa: F401

    THIRD_PARTY_APPS += ["cloudinary", "cloudinary_storage"]
    CLOUDINARY_DISPONIBLE = True
except ImportError:
    CLOUDINARY_DISPONIBLE = False

LOCAL_APPS = [
    "apps.usuarios",
    "apps.core",
    "apps.padron",
    "apps.medico",
    "apps.asistencia",
    "apps.utileria",
    "apps.partidos",
    "apps.agenda",
    "apps.cuotas",
    "apps.reportes",
    "apps.administracion",
    "apps.portal",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "apps.core.middleware.TemporadaActivaMiddleware",
    "apps.portal.middleware.SoloPortalMiddleware",
    "apps.usuarios.middleware.PermisosMiddleware",
    "apps.usuarios.middleware.ActividadMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.contexto_club",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# ---------------------------------------------------------------------------
# Base de datos
# ---------------------------------------------------------------------------

DATABASE_URL = os.getenv("DATABASE_URL")

if DATABASE_URL:
    DATABASES = {"default": dj_database_url.parse(DATABASE_URL, conn_max_age=600)}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Autenticación
# ---------------------------------------------------------------------------

AUTH_USER_MODEL = "usuarios.Usuario"

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]

SITE_ID = 1

LOGIN_URL = "/entrar/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/entrar/"

# --- allauth -------------------------------------------------------------
# El registro está CERRADO. Nadie se crea una cuenta solo: la subcomisión da
# de alta al usuario y recién ahí esa persona puede entrar (con Google o con
# usuario y contraseña). Sin esto, cualquiera con cuenta de Google entraría.

ACCOUNT_ADAPTER = "apps.usuarios.adapters.AdapterCuentaCerrada"
SOCIALACCOUNT_ADAPTER = "apps.usuarios.adapters.AdapterGoogleCerrado"

ACCOUNT_ALLOW_REGISTRATION = False
SOCIALACCOUNT_AUTO_SIGNUP = False

ACCOUNT_LOGIN_METHODS = {"username", "email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "username*", "password1*", "password2*"]
ACCOUNT_EMAIL_VERIFICATION = "none"

# ---------------------------------------------------------------------------
# Correo (para recuperar la contraseña)
# ---------------------------------------------------------------------------
# Se configura con variables de entorno en Render. Sin EMAIL_HOST, los mails
# no salen: en la compu se muestran en la terminal, y en Render la pantalla de
# recuperación avisa que hay que pedirle a la subcomisión.
EMAIL_HOST = os.getenv("EMAIL_HOST", "")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "True").lower() == "true"
EMAIL_TIMEOUT = 15
CORREO_CONFIGURADO = bool(EMAIL_HOST)
EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend"
    if CORREO_CONFIGURADO
    else "django.core.mail.backends.console.EmailBackend"
)
DEFAULT_FROM_EMAIL = os.getenv(
    "DEFAULT_FROM_EMAIL", f"CAAR Vóley <{EMAIL_HOST_USER or 'no-responder@localhost'}>"
)
# El link para elegir contraseña nueva vale 2 horas.
PASSWORD_RESET_TIMEOUT = 2 * 60 * 60
ACCOUNT_SESSION_REMEMBER = True
ACCOUNT_LOGOUT_ON_GET = False

SOCIALACCOUNT_PROVIDERS = {
    "google": {
        "SCOPE": ["profile", "email"],
        "AUTH_PARAMS": {"access_type": "online"},
        "APP": {
            "client_id": os.getenv("GOOGLE_CLIENT_ID", ""),
            "secret": os.getenv("GOOGLE_CLIENT_SECRET", ""),
            "key": "",
        },
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ---------------------------------------------------------------------------
# Idioma y zona horaria
# ---------------------------------------------------------------------------

LANGUAGE_CODE = "es-ar"
TIME_ZONE = "America/Argentina/Buenos_Aires"
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Archivos estáticos y media
# ---------------------------------------------------------------------------

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

CLOUDINARY_URL = os.getenv("CLOUDINARY_URL")
USAR_CLOUDINARY = bool(CLOUDINARY_URL) and CLOUDINARY_DISPONIBLE

STORAGES = {
    "default": {
        "BACKEND": (
            "cloudinary_storage.storage.MediaCloudinaryStorage"
            if USAR_CLOUDINARY
            else "django.core.files.storage.FileSystemStorage"
        )
    },
    "staticfiles": {
        "BACKEND": (
            "whitenoise.storage.CompressedManifestStaticFilesStorage"
            if not DEBUG
            else "django.contrib.staticfiles.storage.StaticFilesStorage"
        )
    },
}

# ---------------------------------------------------------------------------
# Mensajes
# ---------------------------------------------------------------------------

from django.contrib.messages import constants as messages  # noqa: E402

MESSAGE_TAGS = {
    messages.DEBUG: "secondary",
    messages.INFO: "info",
    messages.SUCCESS: "success",
    messages.WARNING: "warning",
    messages.ERROR: "danger",
}

# ---------------------------------------------------------------------------
# Parámetros de la actividad
# ---------------------------------------------------------------------------

CLUB = {
    "nombre": "Club Atlético Argentino de Rojas",
    "sigla": "CAAR",
    "actividad": "Subcomisión de Vóley",
    "localidad": "Rojas, Buenos Aires",
    "instagram": "@caar.voley",
}

# Días de anticipación con que el sistema avisa un vencimiento (apto médico,
# seguro, habilitaciones).
DIAS_AVISO_VENCIMIENTO = 30

# Vigencia por defecto de un apto médico, en días.
VIGENCIA_APTO_MEDICO_DIAS = 365
