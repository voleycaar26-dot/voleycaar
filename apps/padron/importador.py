"""Importador de padrón desde CSV."""

import csv
import io
from datetime import datetime

from django.db import transaction

from apps.core.models import Categoria

from .models import Alumno, Inscripcion, Tutor

COLUMNAS_MINIMAS = {"apellido", "nombre", "dni", "fecha_nacimiento"}

FORMATOS_FECHA = ["%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y"]


def _parsear_fecha(texto):
    texto = (texto or "").strip()
    for formato in FORMATOS_FECHA:
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    return None


def procesar_csv(archivo, categoria_por_defecto=None, simular=True):
    """Devuelve un resumen de lo que hizo (o haría, si simular=True)."""
    contenido = archivo.read()
    if isinstance(contenido, bytes):
        for encoding in ("utf-8-sig", "latin-1"):
            try:
                contenido = contenido.decode(encoding)
                break
            except UnicodeDecodeError:
                continue

    lector = csv.DictReader(io.StringIO(contenido), delimiter=_detectar_delimitador(contenido))
    campos = {(c or "").strip().lower() for c in (lector.fieldnames or [])}

    resumen = {
        "creados": [],
        "actualizados": [],
        "errores": [],
        "inscripciones": 0,
        "simulado": simular,
    }

    faltantes = COLUMNAS_MINIMAS - campos
    if faltantes:
        resumen["errores"].append(
            f"Faltan columnas obligatorias: {', '.join(sorted(faltantes))}."
        )
        return resumen

    with transaction.atomic():
        for nro, fila in enumerate(lector, start=2):
            fila = { (k or "").strip().lower(): (v or "").strip() for k, v in fila.items() }

            dni = fila.get("dni", "").replace(".", "").strip()
            apellido = fila.get("apellido", "")
            nombre = fila.get("nombre", "")

            if not dni or not apellido or not nombre:
                resumen["errores"].append(f"Fila {nro}: falta apellido, nombre o DNI.")
                continue

            nacimiento = _parsear_fecha(fila.get("fecha_nacimiento"))
            if nacimiento is None:
                resumen["errores"].append(
                    f"Fila {nro} ({apellido}): fecha de nacimiento inválida "
                    f"'{fila.get('fecha_nacimiento')}'."
                )
                continue

            alumno = Alumno.objects.filter(dni=dni).first()
            nueva = alumno is None

            if nueva:
                alumno = Alumno(dni=dni)

            alumno.apellido = apellido
            alumno.nombre = nombre
            alumno.fecha_nacimiento = nacimiento
            alumno.telefono = fila.get("telefono", alumno.telefono if not nueva else "")
            alumno.email = fila.get("email", alumno.email if not nueva else "")
            alumno.direccion = fila.get("direccion", alumno.direccion if not nueva else "")
            if fila.get("localidad"):
                alumno.localidad = fila["localidad"]

            if not simular:
                alumno.save()

            (resumen["creados"] if nueva else resumen["actualizados"]).append(
                f"{apellido}, {nombre}"
            )

            # -- Tutor ------------------------------------------------------
            tutor_nombre = fila.get("tutor_nombre", "")
            if tutor_nombre and not simular:
                partes = tutor_nombre.split()
                Tutor.objects.get_or_create(
                    alumno=alumno,
                    telefono=fila.get("tutor_telefono", ""),
                    defaults={
                        "nombre": partes[0] if partes else tutor_nombre,
                        "apellido": " ".join(partes[1:]) if len(partes) > 1 else apellido,
                        "vinculo": fila.get("tutor_vinculo", "tutor").lower()[:10] or "tutor",
                        "es_contacto_principal": True,
                    },
                )

            # -- Inscripción ------------------------------------------------
            categoria = None
            nombre_cat = fila.get("categoria", "")
            if nombre_cat:
                categoria = Categoria.objects.filter(nombre__iexact=nombre_cat, activa=True).first()
                if categoria is None:
                    resumen["errores"].append(
                        f"Fila {nro} ({apellido}): no existe la categoría '{nombre_cat}'."
                    )
            categoria = categoria or categoria_por_defecto

            if categoria and not simular:
                _, creada = Inscripcion.objects.get_or_create(
                    alumno=alumno, categoria=categoria, defaults={"activa": True}
                )
                if creada:
                    resumen["inscripciones"] += 1
            elif categoria:
                resumen["inscripciones"] += 1

        if simular:
            transaction.set_rollback(True)

    return resumen


def _detectar_delimitador(contenido):
    primera = contenido.splitlines()[0] if contenido.splitlines() else ""
    if primera.count(";") > primera.count(","):
        return ";"
    return ","
