"""
Deja el sistema listo para empezar a cargar el padrón.

    python manage.py arrancar

Crea la temporada en curso, las categorías típicas, el usuario administrador
y los vencimientos institucionales que ya se sabe que hay que resolver.
"""

import os
import secrets
from datetime import date

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.core.models import Categoria, Horario, Temporada, Vencimiento
from apps.usuarios.models import Rol, Usuario

CATEGORIAS = [
    ("Escuelita", 1, 6, 11),
    ("Sub-13", 2, 11, 13),
    ("Sub-15", 3, 13, 15),
    ("Sub-17", 4, 15, 17),
    ("Sub-19", 5, 17, 19),
    ("Mayores", 6, 18, None),
]


class Command(BaseCommand):
    help = "Carga la temporada, las categorías y el usuario administrador."

    def add_arguments(self, parser):
        parser.add_argument("--anio", type=int, default=date.today().year)

    @transaction.atomic
    def handle(self, *args, **opciones):
        anio = opciones["anio"]

        temporada, creada = Temporada.objects.get_or_create(
            anio=anio,
            defaults={
                "nombre": f"Temporada {anio}",
                "fecha_inicio": date(anio, 3, 1),
                "fecha_fin": date(anio, 12, 15),
                "activa": True,
            },
        )
        self.stdout.write(
            self.style.SUCCESS(f"{'Creada' if creada else 'Ya existía'}: {temporada}")
        )

        for nombre, orden, edad_min, edad_max in CATEGORIAS:
            categoria, creada = Categoria.objects.get_or_create(
                temporada=temporada,
                nombre=nombre,
                defaults={"orden": orden, "edad_min": edad_min, "edad_max": edad_max},
            )
            if creada:
                Horario.objects.create(
                    categoria=categoria,
                    dia=Horario.Dia.MARTES,
                    hora_inicio="19:00",
                    hora_fin="20:30",
                )
                Horario.objects.create(
                    categoria=categoria,
                    dia=Horario.Dia.JUEVES,
                    hora_inicio="19:00",
                    hora_fin="20:30",
                )
                self.stdout.write(f"  Categoría creada: {nombre}")

        if not Usuario.objects.filter(is_superuser=True).exists():
            # La contraseña sale de ADMIN_PASSWORD; si no está, se genera una al
            # azar y se muestra una sola vez. Nunca una fija en el código: este
            # repo va a estar publicado y adentro hay datos de salud de menores.
            clave = os.getenv("ADMIN_PASSWORD") or secrets.token_urlsafe(12)
            Usuario.objects.create_superuser(
                username="admin",
                email="",
                password=clave,
                first_name="Administración",
                rol=Rol.SUBCOMISION,
            )
            self.stdout.write(
                self.style.WARNING(
                    f"\nUsuario admin creado — usuario: admin · contraseña: {clave}"
                    "\nAnotala ahora: no se vuelve a mostrar. Cambiala apenas entres."
                )
            )

        pendientes = [
            (Vencimiento.Tipo.SEGURO, "Seguro de la actividad", date(anio, 8, 1)),
            (Vencimiento.Tipo.DOCUMENTO, "Código de convivencia", date(anio, 8, 15)),
            (Vencimiento.Tipo.FEDERATIVA, "Delegado y cronograma APV", date(anio, 8, 8)),
        ]
        for tipo, descripcion, vence in pendientes:
            Vencimiento.objects.get_or_create(
                tipo=tipo, descripcion=descripcion, defaults={"fecha_vencimiento": vence}
            )

        self.stdout.write(self.style.SUCCESS("\nListo. Entrá a / y empezá por el padrón."))
