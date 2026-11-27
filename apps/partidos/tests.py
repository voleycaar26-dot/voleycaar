"""Liga: equipos, plantel con números de camiseta y partidos."""

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from apps.core.models import Categoria
from apps.core.tests import crear_datos
from apps.partidos.models import Equipo, IntegranteEquipo, Partido


@override_settings(ALLOWED_HOSTS=["*"])
class EquiposYPartidos(TestCase):
    def setUp(self):
        self.temporada, self.categoria, self.jugadores = crear_datos()
        U = get_user_model()
        self.profe = U.objects.create_user("profe", "", "x", rol="profesor")
        self.categoria.profesor = self.profe
        self.categoria.save()
        self.ins = [j.inscripciones.get() for j in self.jugadores]
        self.client.force_login(self.profe)

    def crear_equipo(self, nombre="CAAR A"):
        self.client.post("/liga/equipos/nuevo/", {"categoria": self.categoria.pk, "nombre": nombre})
        return Equipo.objects.get(nombre=nombre)

    def test_el_profe_arma_su_equipo_sin_repetir_nombre(self):
        equipo = self.crear_equipo()
        self.client.post("/liga/equipos/nuevo/", {"categoria": self.categoria.pk, "nombre": "CAAR A"})
        self.assertEqual(Equipo.objects.filter(nombre="CAAR A").count(), 1)
        self.assertEqual(equipo.categoria, self.categoria)

    def test_plantel_numeros_y_repetidos(self):
        equipo = self.crear_equipo()
        url = f"/liga/equipos/{equipo.pk}/plantel/"
        self.client.post(url, {f"numero_{self.ins[0].pk}": "5", f"numero_{self.ins[1].pk}": "5"})
        self.assertEqual(IntegranteEquipo.objects.filter(equipo=equipo).count(), 1, "El 5 repetido no entra")

        # Se intercambian números en un mismo guardado.
        self.client.post(url, {f"numero_{self.ins[0].pk}": "7", f"numero_{self.ins[1].pk}": "5"})
        numeros = dict(IntegranteEquipo.objects.filter(equipo=equipo).values_list("inscripcion", "numero"))
        self.assertEqual(numeros, {self.ins[0].pk: 7, self.ins[1].pk: 5})

        # Sin número sale del equipo; fuera de 1-99 no se guarda.
        self.client.post(url, {f"numero_{self.ins[0].pk}": "", f"numero_{self.ins[1].pk}": "150"})
        self.assertEqual(IntegranteEquipo.objects.filter(equipo=equipo).count(), 1)

    def test_el_que_solo_entrena_no_aparece(self):
        self.ins[1].compite = False
        self.ins[1].save()
        equipo = self.crear_equipo()
        r = self.client.get(f"/liga/equipos/{equipo.pk}/plantel/")
        self.assertContains(r, self.jugadores[0].nombre)
        self.assertNotContains(r, self.jugadores[1].nombre)

    def test_partido(self):
        equipo = self.crear_equipo()
        url = f"/liga/equipos/{equipo.pk}/partido/"
        self.client.post(url, {"rival": "Sarmiento", "fecha": "2026-09-12", "condicion": "cualquiera"})
        self.assertFalse(Partido.objects.exists(), "Condición inválida")
        self.client.post(url, {"rival": "Sarmiento", "fecha": "2026-09-12", "hora": "18:30", "condicion": Partido.Condicion.values[0]})
        partido = Partido.objects.get()
        self.client.post(f"/liga/partido/{partido.pk}/borrar/")
        self.assertFalse(Partido.objects.exists())

    def test_otro_profe_no_toca_el_equipo(self):
        equipo = self.crear_equipo()
        self.client.force_login(get_user_model().objects.create_user("otro", "", "x", rol="profesor"))
        self.assertEqual(self.client.get(f"/liga/equipos/{equipo.pk}/").status_code, 404)
        self.client.post(f"/liga/equipos/{equipo.pk}/partido/", {"rival": "X", "fecha": "2026-09-12"})
        self.assertFalse(Partido.objects.exists())
