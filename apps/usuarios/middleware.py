"""
Dos controles que corren en cada pedido, para no depender de que cada
pantalla se acuerde de hacerlos:

- `PermisosMiddleware`: si la dirección es de una sección, hace falta permiso
  de "ver" para entrar y de "editar" para guardar. Staff, Actividad y la
  copia de seguridad son solo para la dueña. Y quien tiene una contraseña
  provisoria no puede hacer nada hasta cambiarla.
- `ActividadMiddleware`: anota cada cambio que se guardó y cada descarga de
  datos sensibles, en castellano y con sobre qué fue.
"""

from django.contrib import messages
from django.shortcuts import redirect
from django.urls import Resolver404, resolve

from .permisos import NOMBRE, SOLO_DUENIA, seccion_de

LIBRES_DE_CAMBIO_DE_CLAVE = ("/cambiar-clave/", "/salir/", "/static/", "/accounts/logout/")


def ip_de(request):
    reenviada = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return reenviada.split(",")[0].strip() or request.META.get("REMOTE_ADDR") or None


class PermisosMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        usuario = request.user
        if not usuario.is_authenticated or getattr(usuario, "es_jugador", False):
            return self.get_response(request)
        path = request.path

        if usuario.debe_cambiar_clave and not path.startswith(LIBRES_DE_CAMBIO_DE_CLAVE):
            return redirect("usuarios:cambiar_clave")

        if path.startswith(SOLO_DUENIA) and not usuario.es_duenia:
            return self._sin_permiso(request, "Esa sección la maneja solo la administradora del sistema.")

        seccion = seccion_de(path)
        if seccion:
            escribe = request.method not in ("GET", "HEAD", "OPTIONS")
            permitido = usuario.puede_editar(seccion) if escribe else usuario.puede_ver(seccion)
            if not permitido:
                que = "modificar" if escribe and usuario.puede_ver(seccion) else "entrar a"
                return self._sin_permiso(request, f"No tenés permiso para {que} {NOMBRE[seccion]}.")
        return self.get_response(request)

    def _sin_permiso(self, request, mensaje):
        from .models import Actividad

        Actividad.objects.create(
            usuario=request.user, quien=request.user.get_username(),
            tipo=Actividad.Tipo.SIN_PERMISO, accion="Intentó entrar sin permiso",
            ruta=request.path[:250], ip=ip_de(request),
        )
        messages.error(request, mensaje)
        return redirect("core:tablero")


# --- Registro de actividad ---------------------------------------------------

# Lo que se anota cuando se guarda un formulario (POST) y salió bien.
CAMBIOS = {
    "padron:nueva": "Cargó un jugador nuevo",
    "padron:editar": "Editó los datos de un jugador",
    "padron:inscribir": "Inscribió a un jugador en una categoría",
    "padron:baja": "Dio de baja a un jugador",
    "padron:reactivar": "Reactivó a un jugador",
    "padron:importar": "Importó jugadores desde un archivo",
    "medico:cargar": "Cargó o renovó una ficha médica",
    "medico:rechazar_apto": "Rechazó un apto que mandó un jugador",
    "cuotas:generar": "Emitió cuotas",
    "cuotas:pago": "Registró un cobro",
    "cuotas:cobrar_varias": "Cobró varios meses juntos",
    "cuotas:anular_pago": "Anuló un pago",
    "cuotas:revisar_pago": "Marcó como revisado un pago del portal",
    "cuotas:armar_sorteo": "Armó la lista del sorteo",
    "cuotas:sortear": "Hizo el sorteo",
    "cuotas:sorteo": "Marcó un premio del sorteo como entregado",
    "administracion:nuevo": "Cargó un movimiento en la caja",
    "administracion:editar": "Editó un movimiento de la caja",
    "administracion:borrar": "Borró un movimiento de la caja",
    "agenda:nuevo": "Creó un evento en el calendario",
    "agenda:editar": "Editó un evento del calendario",
    "agenda:recordatorio_nuevo": "Creó un recordatorio",
    "agenda:recordatorio_alternar": "Marcó un recordatorio como hecho o pendiente",
    "agenda:recordatorio_borrar": "Borró un recordatorio",
    "asistencia:tomar": "Tomó asistencia",
    "core:categoria_nueva": "Creó una categoría",
    "core:categoria_editar": "Editó una categoría",
    "core:temporada_nueva": "Creó una temporada",
    "core:temporada_editar": "Editó una temporada",
    "core:vencimiento_nuevo": "Cargó un vencimiento institucional",
    "core:vencimiento_editar": "Editó un vencimiento institucional",
    "partidos:equipo_nuevo": "Armó un equipo",
    "partidos:plantel": "Cambió el plantel o los números de camiseta",
    "partidos:partido_nuevo": "Cargó un partido",
    "partidos:partido_borrar": "Borró un partido",
    "utileria:nuevo": "Cargó un artículo de utilería",
    "utileria:editar": "Editó un artículo de utilería",
    "usuarios:nuevo": "Creó un usuario",
    "usuarios:editar": "Cambió los datos o permisos de un usuario",
    "usuarios:clave_provisoria": "Le puso una contraseña provisoria a un usuario",
    "usuarios:cambiar_clave": "Cambió su contraseña",
    "usuarios:recuperar_elegir": "Eligió una contraseña nueva con el link del correo",
    "portal:registro": "Creó su cuenta del portal",
    "portal:subir_pago": "Avisó un pago desde el portal",
    "portal:subir_apto": "Mandó su apto médico desde el portal",
    "portal:correo": "Cambió su correo",
    "portal:desvincular": "Dio de baja una cuenta del portal",
}

# Lo que se anota cuando se abre (GET): descargas y datos sensibles.
DESCARGAS = {
    "padron:exportar": "Descargó el padrón completo",
    "medico:pdf": "Descargó una ficha médica completa",
    "medico:certificado": "Vio un certificado médico",
    "medico:apto_enviado": "Vio un apto que mandó un jugador",
    "medico:faltantes": "Descargó las fichas de aptos faltantes",
    "cuotas:comprobante": "Vio un comprobante de pago",
    "cuotas:recibo": "Descargó un recibo",
    "cuotas:libre_deuda": "Descargó un libre deuda",
    "administracion:copia": "Descargó la copia de seguridad completa",
    "reportes:pdf": "Descargó un reporte",
    "portal:vista_previa": "Miró el portal de un jugador",
    "portal:recibo": "Descargó su recibo",
    "portal:libre_deuda": "Descargó su libre deuda",
}


def _sobre_que(nombre, kwargs):
    """El objeto del que se trata, en texto, para que el registro se entienda."""
    from apps.administracion.models import Movimiento
    from apps.agenda.models import Evento, Recordatorio
    from apps.core.models import Categoria, Temporada, Vencimiento
    from apps.cuotas.models import Cuota, Pago, Sorteo
    from apps.medico.models import AptoEnviado, FichaMedica
    from apps.padron.models import Alumno
    from apps.partidos.models import Equipo, Partido
    from apps.utileria.models import Articulo

    from .models import Usuario

    modelos = {
        "padron": Alumno, "cuotas:pago": Cuota, "cuotas:anular_pago": Pago, "cuotas:revisar_pago": Pago,
        "cuotas:comprobante": Pago, "cuotas:recibo": Pago, "portal:recibo": Pago,
        "cuotas:sorteo": Sorteo, "cuotas:sortear": Sorteo, "medico:certificado": FichaMedica,
        "medico:apto_enviado": AptoEnviado, "medico:rechazar_apto": AptoEnviado,
        "administracion": Movimiento, "agenda:editar": Evento, "agenda:recordatorio": Recordatorio,
        "utileria": Articulo, "core:categoria": Categoria, "core:temporada": Temporada,
        "core:vencimiento": Vencimiento, "partidos:partido_borrar": Partido, "partidos": Equipo,
        "usuarios": Usuario,
    }
    try:
        if "alumno_pk" in kwargs:
            return str(Alumno.objects.get(pk=kwargs["alumno_pk"]))
        if "categoria_pk" in kwargs:
            return str(Categoria.objects.get(pk=kwargs["categoria_pk"]))
        if "ficha_pk" in kwargs:
            return str(FichaMedica.objects.get(pk=kwargs["ficha_pk"]).alumno)
        if "pk" in kwargs:
            modelo = next(
                (m for clave, m in sorted(modelos.items(), key=lambda x: -len(x[0])) if nombre.startswith(clave)),
                None,
            )
            if modelo:
                return str(modelo.objects.get(pk=kwargs["pk"]))[:250]
    except Exception:  # noqa: BLE001 — el registro nunca rompe una pantalla
        return ""
    return ""


class ActividadMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        anotar = None
        if request.user.is_authenticated or request.path.startswith(("/portal/crear-cuenta/", "/recuperar/")):
            try:
                match = resolve(request.path)
            except Resolver404:
                match = None
            if match and match.view_name:
                if request.method == "POST" and match.view_name in CAMBIOS:
                    anotar = ("cambio", CAMBIOS[match.view_name], match)
                elif request.method == "GET" and match.view_name in DESCARGAS:
                    anotar = ("descarga", DESCARGAS[match.view_name], match)
        # Antes de la vista: si la acción borra algo, después ya no se puede nombrar.
        detalle = _sobre_que(anotar[2].view_name, anotar[2].kwargs) if anotar else ""

        respuesta = self.get_response(request)

        if anotar and self._salio_bien(request, respuesta):
            from .models import Actividad

            usuario = request.user if request.user.is_authenticated else None
            Actividad.objects.create(
                usuario=usuario,
                quien=usuario.get_username() if usuario else "(sin sesión)",
                tipo=anotar[0], accion=anotar[1],
                detalle=detalle or _sobre_que(anotar[2].view_name, anotar[2].kwargs),
                ruta=request.path[:250], ip=ip_de(request),
            )
        return respuesta

    @staticmethod
    def _salio_bien(request, respuesta):
        if respuesta.status_code >= 400:
            return False
        if request.method == "POST":
            # Un formulario con errores vuelve a mostrarse (200) o redirige con
            # un mensaje de error: eso no es un cambio hecho.
            if respuesta.status_code == 200 and "html" in respuesta.get("Content-Type", ""):
                return False
            pendientes = getattr(getattr(request, "_messages", None), "_queued_messages", [])
            if any(m.level >= messages.ERROR for m in pendientes):
                return False
        return True
