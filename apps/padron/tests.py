"""Padrón: alta, tutores, inscripción, baja y lo que ve el profesor."""

from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from apps.core.models import Categoria
from apps.core.tests import crear_datos
from apps.padron.models import Alumno, Inscripcion, Tutor


def datos_jugador(**extra):
    datos = {
        "apellido": "Torres", "nombre": "Mateo", "dni": "45111222",
        "fecha_nacimiento": "2012-05-04", "sexo": "M",
        "tutores-TOTAL_FORMS": "1", "tutores-INITIAL_FORMS": "0",
        "tutores-MIN_NUM_FORMS": "0", "tutores-MAX_NUM_FORMS": "1000",
        "tutores-0-apellido": "Torres", "tutores-0-nombre": "Laura",
        "tutores-0-vinculo": "madre", "tutores-0-telefono": "2475 15 123456",
        "tutores-0-es_contacto_principal": "on",
    }
    datos.update(extra)
    return datos


@override_settings(ALLOWED_HOSTS=["*"])
class AltaYEdicion(TestCase):
    def setUp(self):
        self.temporada, self.categoria, _ = crear_datos()
        self.client.force_login(get_user_model().objects.create_superuser("jefa", "", "x"))

    def test_alta_con_tutor(self):
        r = self.client.post("/padron/nueva/", datos_jugador())
        jugador = Alumno.objects.get(dni="45111222")
        self.assertRedirects(r, jugador.get_absolute_url())
        self.assertEqual(jugador.tutores.get().telefono_wa, "5492475123456")

    def test_si_el_tutor_tiene_un_error_no_se_guarda_nada(self):
        r = self.client.post("/padron/nueva/", datos_jugador(**{"tutores-0-telefono": ""}))
        self.assertEqual(r.status_code, 200, "Vuelve al formulario con el error")
        self.assertFalse(Alumno.objects.filter(dni="45111222").exists())
        self.assertContains(r, "Revisá los datos del tutor")

    def test_editar_con_tutor_invalido_no_pierde_nada(self):
        self.client.post("/padron/nueva/", datos_jugador())
        jugador = Alumno.objects.get(dni="45111222")
        tutor = jugador.tutores.get()
        datos = datos_jugador(**{
            "nombre": "Mateo Cambiado",
            "tutores-INITIAL_FORMS": "1", "tutores-0-id": str(tutor.pk), "tutores-0-alumno": str(jugador.pk),
            "tutores-0-telefono": "",
        })
        r = self.client.post(f"/padron/{jugador.pk}/editar/", datos)
        self.assertEqual(r.status_code, 200)
        jugador.refresh_from_db()
        self.assertEqual(jugador.nombre, "Mateo", "No se guardó a medias")
        self.assertEqual(Tutor.objects.get(pk=tutor.pk).telefono, "2475 15 123456")

    def test_dni_repetido(self):
        self.client.post("/padron/nueva/", datos_jugador())
        r = self.client.post("/padron/nueva/", datos_jugador(nombre="Otro"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Alumno.objects.filter(dni="45111222").count(), 1)


@override_settings(ALLOWED_HOSTS=["*"])
class InscripcionBajaYReactivacion(TestCase):
    def setUp(self):
        self.temporada, self.categoria, (self.jugador, _) = crear_datos()
        self.otra = Categoria.objects.create(temporada=self.temporada, nombre="Mayores")
        self.client.force_login(get_user_model().objects.create_superuser("jefa", "", "x"))

    def test_inscribir_sin_duplicar(self):
        url = f"/padron/{self.jugador.pk}/inscribir/"
        datos = {"categoria": self.otra.pk, "fecha_inscripcion": "2026-03-01", "compite": "on"}
        self.client.post(url, datos)
        self.client.post(url, datos)
        self.assertEqual(Inscripcion.objects.filter(alumno=self.jugador, categoria=self.otra).count(), 1)

    def test_baja_cierra_inscripciones_y_no_borra(self):
        self.client.post(f"/padron/{self.jugador.pk}/baja/", {"motivo_baja": "Se mudó"})
        self.jugador.refresh_from_db()
        self.assertEqual(self.jugador.estado, Alumno.Estado.BAJA)
        self.assertEqual(self.jugador.motivo_baja, "Se mudó")
        self.assertFalse(self.jugador.inscripciones.filter(activa=True).exists())

    def test_reactivar_solo_con_el_boton(self):
        self.client.post(f"/padron/{self.jugador.pk}/baja/", {"motivo_baja": "x"})
        # Abrir el link (GET) no reactiva: así no lo dispara una vista previa.
        self.assertEqual(self.client.get(f"/padron/{self.jugador.pk}/reactivar/").status_code, 405)
        self.jugador.refresh_from_db()
        self.assertEqual(self.jugador.estado, Alumno.Estado.BAJA)
        self.client.post(f"/padron/{self.jugador.pk}/reactivar/")
        self.jugador.refresh_from_db()
        self.assertEqual(self.jugador.estado, Alumno.Estado.ACTIVO)


@override_settings(ALLOWED_HOSTS=["*"])
class LoQueVeElProfesor(TestCase):
    def setUp(self):
        self.temporada, self.categoria, (self.suyo, self.ajeno) = crear_datos()
        U = get_user_model()
        self.profe = U.objects.create_user("profe", "", "x", rol="profesor")
        self.categoria.profesor = self.profe
        self.categoria.save()
        otra = Categoria.objects.create(temporada=self.temporada, nombre="Mayores")
        self.ajeno.inscripciones.update(categoria=otra)
        self.client.force_login(self.profe)

    def test_solo_sus_jugadores(self):
        self.assertEqual(self.client.get(self.suyo.get_absolute_url()).status_code, 200)
        self.assertEqual(self.client.get(self.ajeno.get_absolute_url()).status_code, 404)
        h = self.client.get("/padron/").content.decode()
        self.assertIn(self.suyo.apellido + ", " + self.suyo.nombre, h)
        self.assertNotIn(self.ajeno.nombre, h)

    def test_no_edita_ni_exporta(self):
        self.assertEqual(self.client.get(f"/padron/{self.suyo.pk}/editar/").status_code, 302)
        self.assertEqual(self.client.get("/padron/exportar/").status_code, 302)
        self.client.post(f"/padron/{self.suyo.pk}/baja/", {"motivo_baja": "x"})
        self.suyo.refresh_from_db()
        self.assertEqual(self.suyo.estado, Alumno.Estado.ACTIVO)

    def test_ficha_ajena_en_blanco_no(self):
        self.assertEqual(self.client.get(f"/medico/jugador/{self.ajeno.pk}/en-blanco/").status_code, 404)

    def test_exportar_la_subcomision_si(self):
        self.client.force_login(get_user_model().objects.create_superuser("jefa", "", "x"))
        r = self.client.get("/padron/exportar/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(self.ajeno.dni, r.content.decode("utf-8-sig"))
