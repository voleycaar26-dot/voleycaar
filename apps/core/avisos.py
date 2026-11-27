"""
Lo que hay que resolver, según quién mira. Alimenta la campanita (el número)
y la pantalla de Avisos (la lista).

Cada aviso es algo accionable con un botón que lleva a resolverlo. Si no se
puede hacer nada al respecto, no es un aviso.
"""

from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

URGENTE, ATENCION = "urgente", "atencion"


def _aviso(nivel, titulo, detalle, url, boton):
    return {"nivel": nivel, "titulo": titulo, "detalle": detalle, "url": url, "boton": boton}


def _plural(n, singular, plural):
    return singular if n == 1 else plural


def _nombres(personas, maximo=4):
    nombres = [f"{p.nombre} {p.apellido}" for p in personas[:maximo]]
    resto = len(personas) - maximo
    return ", ".join(nombres) + (f" y {resto} más" if resto > 0 else "")


def pagos_sin_revisar():
    from apps.cuotas.models import Pago

    return (
        Pago.objects.vigentes()
        .filter(origen=Pago.Origen.PORTAL, revisado_en__isnull=True)
        .select_related("cuota__inscripcion__alumno", "cuota__inscripcion__categoria")
        .order_by("registrado_en")
    )


def aptos_pendientes():
    from apps.medico.models import AptoEnviado

    return (
        AptoEnviado.objects.filter(estado=AptoEnviado.Estado.PENDIENTE)
        .select_related("alumno").order_by("subido_en")
    )


def _jugadores_sin_apto(usuario):
    """(sin apto vigente, apto por vencer) entre los activos que le tocan."""
    from apps.padron.models import Alumno

    jugadores = Alumno.objects.filter(estado=Alumno.Estado.ACTIVO).prefetch_related("fichas_medicas")
    if usuario.es_profesor:
        jugadores = jugadores.filter(
            inscripciones__categoria__profesor=usuario, inscripciones__activa=True
        ).distinct()
    sin, por_vencer = [], []
    for j in jugadores.order_by("apellido", "nombre"):
        fichas = sorted(j.fichas_medicas.all(), key=lambda f: f.fecha_emision, reverse=True)
        estado = fichas[0].estado if fichas else "sin_ficha"
        if estado in ("sin_ficha", "vencida", "no_apta"):
            sin.append(j)
        elif estado == "por_vencer":
            por_vencer.append(j)
    return sin, por_vencer


def avisos(usuario):
    if not usuario.is_authenticated or getattr(usuario, "es_jugador", False):
        return []
    lista = []
    hoy = timezone.localdate()

    # --- Lo que mandaron los jugadores desde el portal --------------------
    if usuario.puede_editar("medico"):
        for a in aptos_pendientes():
            lista.append(_aviso(
                URGENTE, f"Apto médico de {a.alumno} para aprobar",
                f"Lo mandó desde el portal el {a.subido_en:%d/%m}.",
                f"{reverse('medico:cargar', args=[a.alumno_id])}?apto={a.pk}", "Revisar",
            ))
    if usuario.ve_datos_economicos:
        pagos = list(pagos_sin_revisar())
        if pagos:
            lista.append(_aviso(
                URGENTE,
                f"{len(pagos)} {_plural(len(pagos), 'pago cargado', 'pagos cargados')} por jugadores sin revisar",
                "De " + _nombres([p.cuota.jugador for p in pagos]) + ". Ya cuentan como pagos: mirá los comprobantes.",
                f"{reverse('cuotas:lista')}?origen=sin_revisar", "Revisar",
            ))

    # --- Institucional ------------------------------------------------------
    if usuario.puede_ver("institucional"):
        from apps.core.models import Vencimiento

        for v in Vencimiento.objects.filter(resuelto=False):
            if v.estado == "vencido":
                lista.append(_aviso(URGENTE, f"Venció: {v.descripcion}",
                                    f"{v.get_tipo_display()} · venció el {v.fecha_vencimiento:%d/%m/%Y}.",
                                    reverse("core:vencimiento_editar", args=[v.pk]), "Ver"))
            elif v.estado == "por_vencer":
                lista.append(_aviso(ATENCION, f"Vence pronto: {v.descripcion}",
                                    f"{v.get_tipo_display()} · vence el {v.fecha_vencimiento:%d/%m/%Y}.",
                                    reverse("core:vencimiento_editar", args=[v.pk]), "Ver"))

    # --- Aptos médicos ------------------------------------------------------
    if usuario.puede_ver("padron"):
        sin, por_vencer = _jugadores_sin_apto(usuario)
        url = f"{reverse('padron:lista')}?medico=faltante"
        if sin:
            lista.append(_aviso(
                URGENTE, f"{len(sin)} {_plural(len(sin), 'jugador', 'jugadores')} sin apto médico vigente",
                _nombres(sin) + ". Sin apto no compiten.", url, "Ver quiénes",
            ))
        if por_vencer:
            lista.append(_aviso(
                ATENCION,
                f"A {len(por_vencer)} {_plural(len(por_vencer), 'jugador', 'jugadores')} se le vence el apto "
                f"en menos de {settings.DIAS_AVISO_VENCIMIENTO} días",
                _nombres(por_vencer) + ".", f"{reverse('padron:lista')}?medico=por_vencer", "Ver quiénes",
            ))

    # --- Cuotas y sorteo ------------------------------------------------------
    if usuario.ve_datos_economicos:
        from apps.cuotas.models import Cuota, Sorteo
        from apps.cuotas.sorteo import ya_se_puede_sortear

        vencidas = list(Cuota.objects.vencidas().select_related("inscripcion__alumno"))
        if vencidas:
            personas = {c.inscripcion.alumno_id for c in vencidas}
            total = sum(c.saldo for c in vencidas)
            lista.append(_aviso(
                ATENCION,
                f"{len(vencidas)} {_plural(len(vencidas), 'cuota vencida', 'cuotas vencidas')} "
                f"de {len(personas)} {_plural(len(personas), 'jugador', 'jugadores')}",
                f"Deben ${total:.0f} en total.", reverse("cuotas:recordatorios"), "Recordar",
            ))

        mes = hoy.replace(day=1)
        se_puede, _ = ya_se_puede_sortear(mes)
        if usuario.puede_editar("sorteo") and se_puede and not Sorteo.objects.filter(periodo=mes).exists():
            lista.append(_aviso(
                ATENCION, f"Ya se puede armar el sorteo de {date_format(mes, 'F').lower()}",
                "Cerró el día 10: la lista de quienes pagaron al día está completa.",
                f"{reverse('cuotas:sorteos')}?periodo={mes:%Y-%m}", "Armar",
            ))

    # --- Recordatorios del calendario ----------------------------------------
    if usuario.puede_ver("calendario") or usuario.es_profesor:
        from apps.agenda.models import Recordatorio

        for r in Recordatorio.objects.filter(hecho=False, fecha__lte=hoy).order_by("fecha"):
            lista.append(_aviso(
                URGENTE if r.fecha < hoy else ATENCION, r.texto,
                "Es para hoy." if r.fecha == hoy else f"Era para el {r.fecha:%d/%m}.",
                reverse("agenda:recordatorios"), "Ver",
            ))

    lista.sort(key=lambda a: a["nivel"] != URGENTE)
    return lista
