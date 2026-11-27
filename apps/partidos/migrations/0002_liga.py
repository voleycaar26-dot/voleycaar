"""
De "Partidos" a "Liga".

El partido dejó de colgar de la categoría y pasó a colgar de un equipo, y el
número de camiseta se movió del partido al equipo: se asigna una vez por
temporada en vez de recargarse cada sábado.

La migración no tira nada. Por cada categoría que ya tenía partidos se crea un
equipo con su nombre, los partidos quedan apuntando ahí, y las entregas de
camiseta se convierten en integrantes conservando el número. Si una jugadora
tenía números distintos en dos partidos, se queda con el del partido más
reciente y el otro se anota en observaciones.
"""

import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def a_equipos(apps, schema_editor):
    Categoria = apps.get_model("core", "Categoria")
    Equipo = apps.get_model("partidos", "Equipo")
    Integrante = apps.get_model("partidos", "IntegranteEquipo")
    Partido = apps.get_model("partidos", "Partido")
    Entrega = apps.get_model("partidos", "EntregaCamiseta")

    for categoria in Categoria.objects.filter(partidos__isnull=False).distinct():
        equipo = Equipo.objects.create(categoria=categoria, nombre=categoria.nombre)
        Partido.objects.filter(categoria=categoria).update(equipo=equipo)

        # Del partido más viejo al más nuevo: el último número gana.
        vistos = {}
        for entrega in Entrega.objects.filter(partido__categoria=categoria).order_by(
            "partido__fecha"
        ):
            anterior = vistos.get(entrega.inscripcion_id)
            if anterior and anterior.numero != entrega.numero:
                anterior.observaciones = (
                    f"{anterior.observaciones} · antes usó la #{anterior.numero}"
                ).strip(" ·")[:140]
            if anterior:
                anterior.numero = entrega.numero
                anterior.devuelta = entrega.devuelta
                anterior.save()
                continue
            vistos[entrega.inscripcion_id] = Integrante.objects.create(
                equipo=equipo,
                inscripcion_id=entrega.inscripcion_id,
                numero=entrega.numero,
                devuelta=entrega.devuelta,
                observaciones=entrega.observaciones,
            )


def sin_equipos(apps, schema_editor):
    """Vuelta atrás: el partido recupera la categoría de su equipo."""
    Partido = apps.get_model("partidos", "Partido")
    for partido in Partido.objects.select_related("equipo"):
        partido.categoria_id = partido.equipo.categoria_id
        partido.save(update_fields=["categoria"])


class Migration(migrations.Migration):

    dependencies = [
        ("partidos", "0001_initial"),
        ("core", "0002_initial"),
        ("padron", "0002_inscripcion_compite"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Equipo",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                ("nombre", models.CharField(help_text="Por ejemplo: Sub-15 · Regional APV. Si hay uno solo, alcanza con la categoría.", max_length=80, verbose_name="nombre")),
                ("torneo", models.CharField(blank=True, max_length=90, verbose_name="torneo")),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("observaciones", models.CharField(blank=True, max_length=200, verbose_name="observaciones")),
                ("creado_en", models.DateTimeField(auto_now_add=True, verbose_name="creado")),
                ("categoria", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="equipos", to="core.categoria", verbose_name="categoría")),
            ],
            options={"verbose_name": "equipo", "verbose_name_plural": "equipos", "ordering": ["categoria__orden", "nombre"]},
        ),
        migrations.CreateModel(
            name="IntegranteEquipo",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                ("numero", models.PositiveSmallIntegerField(validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(99)], verbose_name="número de camiseta")),
                ("devuelta", models.BooleanField(default=False, help_text="Se tilda al cierre, cuando la camiseta vuelve al club.", verbose_name="camiseta devuelta")),
                ("observaciones", models.CharField(blank=True, max_length=140, verbose_name="observaciones")),
                ("actualizado_en", models.DateTimeField(auto_now=True, verbose_name="última modificación")),
                ("equipo", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="integrantes", to="partidos.equipo", verbose_name="equipo")),
                ("inscripcion", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="equipos", to="padron.inscripcion", verbose_name="inscripción")),
                ("registrado_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="camisetas_asignadas", to=settings.AUTH_USER_MODEL, verbose_name="asignado por")),
            ],
            options={"verbose_name": "integrante", "verbose_name_plural": "integrantes", "ordering": ["numero"]},
        ),
        migrations.AddConstraint(
            model_name="equipo",
            constraint=models.UniqueConstraint(fields=("categoria", "nombre"), name="un_nombre_de_equipo_por_categoria"),
        ),
        migrations.AddConstraint(
            model_name="integranteequipo",
            constraint=models.UniqueConstraint(fields=("equipo", "inscripcion"), name="una_vez_por_equipo"),
        ),
        migrations.AddConstraint(
            model_name="integranteequipo",
            constraint=models.UniqueConstraint(fields=("equipo", "numero"), name="un_numero_por_equipo"),
        ),
        # El equipo entra como opcional para poder llenarlo con los datos que ya hay.
        migrations.AddField(
            model_name="partido",
            name="equipo",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name="partidos", to="partidos.equipo", verbose_name="equipo"),
        ),
        migrations.RunPython(a_equipos, sin_equipos),
        migrations.AlterField(
            model_name="partido",
            name="equipo",
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="partidos", to="partidos.equipo", verbose_name="equipo"),
        ),
        migrations.AlterField(
            model_name="partido",
            name="hora",
            field=models.TimeField(blank=True, null=True, verbose_name="horario"),
        ),
        migrations.AlterField(
            model_name="partido",
            name="lugar",
            field=models.CharField(blank=True, max_length=90, verbose_name="locación"),
        ),
        migrations.RemoveField(model_name="partido", name="categoria"),
        migrations.RemoveField(model_name="partido", name="torneo"),
        migrations.DeleteModel(name="EntregaCamiseta"),
    ]
