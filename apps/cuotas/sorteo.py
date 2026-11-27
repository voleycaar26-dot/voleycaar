"""
Quién entra en el sorteo del mes, y el sorteo en sí.

La regla, escrita igual que se le explica a una familia:

    Participan los jugadores activos que pagaron la cuota de ese mes hasta el
    día 10, y que no deben ningún mes anterior.

    Cuanto antes se paga, más chances: el día 1 suma 10, el 2 suma 9, y así
    hasta el día 10, que suma 1. Desde el 11 no entra.

- Lo que se paga por adelantado (antes del día 1) cuenta como el día 1: 10.
- El corte es el día 10 aunque la cuota tenga otro vencimiento.
- La cuota no se paga en partes, así que cuenta el día de ese pago.
- Las cuotas exentas (becas) no participan: no hay pago que premiar.

Las chances se convierten en números del 000 al 999 (ver `repartir_numeros`)
y después la app saca los números ganadores (ver `sortear`).
- Un pago anulado no cuenta.

Si la comisión cambia la regla, se cambia acá y en ningún otro lado.
"""

import re
import secrets
from decimal import Decimal

from django.utils import timezone

from apps.padron.models import Alumno

from .models import Cuota

# El generador del sistema operativo: no se puede predecir ni repetir.
_azar = secrets.SystemRandom()

MAXIMO_DE_CHANCES = 10
DIA_DE_CORTE = 10


def corte(periodo):
    """El último día para entrar en el sorteo de ese mes: el 10."""
    return periodo.replace(day=DIA_DE_CORTE)


def chances_por_fecha(fecha_pago, periodo):
    """Día 1 (o antes) → 10, día 2 → 9, … día 10 → 1. Después del 10 → 0."""
    if fecha_pago < periodo:
        return MAXIMO_DE_CHANCES
    if fecha_pago > corte(periodo):
        return 0
    return MAXIMO_DE_CHANCES + 1 - fecha_pago.day


def _completo_el(cuota):
    """El día en que quedó paga la cuota (el último pago que la completó)."""
    acumulado = Decimal("0")
    for p in sorted((p for p in cuota.pagos.all() if not p.anulado), key=lambda p: (p.fecha, p.pk)):
        acumulado += p.monto
        if acumulado >= cuota.monto:
            return p.fecha
    return None


def evaluar(periodo):
    """
    Devuelve (participantes, excluidos).

    `participantes` es una lista de {"jugador", "chances", "pago_el"};
    `excluidos`, una lista de (jugador, motivo) para poder contestar
    "¿por qué no entré?".
    """
    cuotas_mes = (
        Cuota.objects.filter(periodo=periodo, inscripcion__alumno__estado=Alumno.Estado.ACTIVO)
        .select_related("inscripcion__alumno", "inscripcion__categoria")
        .prefetch_related("pagos")
    )
    por_jugador = {}
    for c in cuotas_mes:
        por_jugador.setdefault(c.inscripcion.alumno_id, []).append(c)

    # Quién debe algún mes anterior (lo que debe hoy, no lo que debía entonces).
    con_deuda_anterior = set(
        Cuota.objects.impagas()
        .filter(periodo__lt=periodo)
        .values_list("inscripcion__alumno_id", flat=True)
    )

    participantes, excluidos = [], []
    for alumno_id, cuotas in por_jugador.items():
        jugador = cuotas[0].jugador
        a_pagar = [c for c in cuotas if not c.exenta]
        if not a_pagar:
            excluidos.append((jugador, "Tiene la cuota exenta"))
            continue

        motivo, completo = None, []
        for c in a_pagar:
            vigentes = [p for p in c.pagos.all() if not p.anulado]
            total = sum((p.monto for p in vigentes), Decimal("0"))
            fecha = _completo_el(c)
            if fecha and chances_por_fecha(fecha, periodo):
                completo.append(fecha)
                continue
            if fecha:
                motivo = f"Pagó el {fecha:%d/%m}, después del día {DIA_DE_CORTE}"
            elif total > 0:
                motivo = "Pagó una parte de la cuota"
            else:
                motivo = "No pagó la cuota del mes"
            break

        if not motivo and alumno_id in con_deuda_anterior:
            motivo = "Debe un mes anterior"

        if motivo:
            excluidos.append((jugador, motivo))
        else:
            # Si está en dos categorías, cuenta la cuota que pagó más tarde.
            pago_el = max(completo)
            participantes.append(
                {"jugador": jugador, "pago_el": pago_el, "chances": chances_por_fecha(pago_el, periodo)}
            )

    participantes.sort(key=lambda p: (-p["chances"], p["jugador"].apellido, p["jugador"].nombre))
    excluidos.sort(key=lambda e: (e[0].apellido, e[0].nombre))
    return participantes, excluidos


def ya_se_puede_sortear(periodo):
    """
    Recién desde el 11: antes, la lista no está cerrada y quien paga el
    día 10 quedaría afuera. Devuelve (se_puede, día de corte).
    """
    if not Cuota.objects.filter(periodo=periodo).exists():
        return False, None
    return timezone.localdate() > corte(periodo), corte(periodo)


NUMEROS = 1000  # del 000 al 999


def repartir_numeros(participantes):
    """
    Reparte los números del 000 al 999 en proporción a las chances.

    Cada una recibe la parte entera de lo que le toca (1000 × sus chances /
    el total de chances); los números que sobran por redondeo van a las de
    mayor resto, y si empatan se desempata al azar. Después se mezclan, así
    nadie tiene "los números de arriba".

    Devuelve una lista de mil jugadores: la posición es el número.
    """
    total = sum(p["chances"] for p in participantes)
    if not total:
        return []
    cuotas = []
    for p in participantes:
        exacto = NUMEROS * p["chances"] / total
        cuotas.append([p["jugador"], int(exacto), exacto - int(exacto), _azar.random()])
    sobran = NUMEROS - sum(c[1] for c in cuotas)
    for c in sorted(cuotas, key=lambda c: (c[2], c[3]), reverse=True)[:sobran]:
        c[1] += 1

    urna = [jugador for jugador, cantidad, _, _ in cuotas for _ in range(cantidad)]
    _azar.shuffle(urna)
    return urna


def sortear(duenios, premios):
    """
    El bolillero: saca números del 000 al 999 al azar (sin repetir número)
    hasta tener un ganador distinto por premio.

    `duenios` es {número: jugador}. Devuelve (ganadores, salieron):
    ganadores = [(jugador, número)] en orden de premio; salieron = todos los
    números que se sacaron, en orden, incluidos los de alguien que ya había
    ganado (que pasan al siguiente).
    """
    bolillero = list(range(NUMEROS))
    _azar.shuffle(bolillero)
    salieron, ganadores = [], []
    for numero in bolillero:
        if len(ganadores) == premios:
            break
        salieron.append(numero)
        jugador = duenios.get(numero)
        if jugador is None or any(g[0] == jugador for g in ganadores):
            continue
        ganadores.append((jugador, numero))
    return ganadores, salieron
