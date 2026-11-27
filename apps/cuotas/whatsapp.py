"""
Recordatorio de deuda por WhatsApp.

No manda nada solo: arma un link `wa.me` con el mensaje ya escrito, y la
persona que cobra lo abre, lo lee y lo manda desde su teléfono. Que lo mande
un humano es a propósito: en un club chico se conoce a cada familia, y a veces
hay que cambiar una palabra o directamente no mandarlo.
"""

import re
from urllib.parse import quote

from django.conf import settings
from django.utils.formats import date_format


def numero_wa(telefono):
    """
    Deja el número como lo pide WhatsApp: 549 + característica + número, sin
    el 0 ni el 15. "02474 15-123456" → "5492474123456".

    El 15 hay que sacarlo: con el 15 adentro el link abre WhatsApp pero no
    encuentra a nadie, y quien cobra cree que la familia no tiene WhatsApp.
    """
    crudo = (telefono or "").strip()
    limpio = "".join(c for c in crudo if c.isdigit())
    if not limpio:
        return ""
    if limpio.startswith("549"):
        return limpio
    if limpio.startswith("54"):
        limpio = limpio[2:]
    if limpio.startswith("0"):
        limpio = limpio[1:]

    # Si el 15 viene separado ("2474 15 123456", "(2474) 15-123456"), es ese.
    partes = [p for p in re.split(r"[^\d]+", crudo) if p]
    if partes and partes[0] in ("54", "549"):
        partes = partes[1:]
    for i, parte in enumerate(partes[1:], start=1):
        if parte.startswith("15") and len(limpio) == 12:
            antes = "".join(partes[:i]).lstrip("0")
            limpio = antes + parte[2:] + "".join(partes[i + 1:])
            break
    else:
        # Todo junto: un número argentino tiene 10 dígitos sin el 15. Si
        # sobran 2 y hay un 15 después de una característica de 2 a 4
        # dígitos, se saca (se prueba primero la de 4, que es la de Rojas).
        if len(limpio) == 12:
            for largo in (4, 3, 2):
                if limpio[largo:largo + 2] == "15":
                    limpio = limpio[:largo] + limpio[largo + 2:]
                    break
    return f"549{limpio}"


def destinatario(jugador):
    """
    A quién se le escribe: al tutor principal; si es mayor de edad y no hay
    tutor con teléfono, a ella. Devuelve (nombre, número) o (None, "").
    """
    tutor = jugador.tutor_principal
    if tutor and numero_wa(tutor.telefono):
        return tutor.nombre, numero_wa(tutor.telefono)
    if not jugador.es_menor and numero_wa(jugador.telefono):
        return jugador.nombre, numero_wa(jugador.telefono)
    return None, ""


def mensaje_recordatorio(jugador, cuotas, nombre=None):
    meses = [date_format(c.periodo, "F Y").lower() for c in cuotas]
    total = sum(c.saldo for c in cuotas)
    if len(meses) == 1:
        detalle = f"la cuota de {meses[0]}"
    else:
        detalle = "las cuotas de " + ", ".join(meses[:-1]) + f" y {meses[-1]}"
    saludo = f"Hola {nombre}" if nombre else "Hola"
    club = settings.CLUB
    return (
        f"{saludo}, te escribimos de la {club['actividad']} del {club['sigla']}. "
        f"Te recordamos que de {jugador.nombre} está pendiente {detalle}, "
        f"por un total de ${total:.0f}. "
        "Si ya lo pagaste, avisanos así lo cargamos. ¡Gracias!"
    )


def link_recordatorio(jugador, cuotas):
    """El link listo, o "" si no hay deuda o no hay a quién escribirle."""
    cuotas = [c for c in cuotas if not c.exenta and c.saldo > 0]
    if not cuotas:
        return ""
    nombre, numero = destinatario(jugador)
    if not numero:
        return ""
    return f"https://wa.me/{numero}?text={quote(mensaje_recordatorio(jugador, cuotas, nombre))}"


def link_ganador(sorteo, jugador, premio):
    """Aviso a la familia de quien ganó un premio."""
    nombre, numero = destinatario(jugador)
    if not numero:
        return ""
    club = settings.CLUB
    mes = date_format(sorteo.periodo, "F").lower()
    texto = (
        f"{'Hola ' + nombre if nombre else 'Hola'}, te escribimos de la {club['actividad']} "
        f"del {club['sigla']}. ¡{jugador.nombre} ganó el sorteo de {mes} entre los "
        f"jugadores que pagaron la cuota al día! El premio es: {premio}. "
        "Escribinos y coordinamos la entrega. ¡Felicitaciones y gracias por estar al día!"
    )
    return f"https://wa.me/{numero}?text={quote(texto)}"
