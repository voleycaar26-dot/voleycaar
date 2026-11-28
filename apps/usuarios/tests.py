"""Permisos por usuario, alta desde Staff con contraseña provisoria y registro de actividad."""

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from apps.core.tests import crear_datos, todas_las_urls
from apps.cuotas.models import Cuota, Pago
from apps.usuarios.models import Actividad
from apps.usuarios.permisos import CLAVES, plantilla

CLAVE = "Comision-Rojas-26"


def datos_staff(**extra):
    datos = {
        "first_name": "Laura", "last_name": "Gómez", "dni": "30.111.222", "username": "laura.gomez", "email": "",
        "rol": "tesoreria", "cargo": "Tesorera", "telefono": "", "clave_provisoria": CLAVE,
    }
    datos.update({f"perm_{c}": v for c, v in plantilla("tesoreria").items()})
    datos.update(extra)
    return datos


@override_settings(ALLOWED_HOSTS=["*"])
class Base(TestCase):
    def setUp(self):
        self.temporada, self.categoria, (self.jugador, _) = crear_datos()
        self.cuota = Cuota.objects.create(
            inscripcion=self.jugador.inscripciones.get(), periodo=date(2026, 8, 1),
            monto=Decimal("15000"), vencimiento=date(2026, 8, 10),
        )
        U = get_user_model()
        self.duenia = U.objects.create_superuser("duenia", "", "x")
        self.profe = U.objects.create_user("profe", "", "x", rol="profesor")
        self.categoria.profesor = self.profe
        self.categoria.save()

    def con_permisos(self, usuario, **niveles):
        usuario.permisos = {**{c: "nada" for c in CLAVES}, **niveles}
        usuario.save()
        return usuario


class PermisosPorSeccion(Base):
    def test_el_profe_no_entra_a_nada_de_comision(self):
        self.client.force_login(self.profe)
        h = self.client.get("/").content.decode()
        self.assertNotIn('id="grupo-comision"', h)
        self.assertNotIn('href="/temporadas/"', h)
        self.assertNotIn('href="/staff/"', h)
        for url in ("/cuotas/", "/administracion/", "/reportes/", "/institucional/", "/seguros/",
                    "/temporadas/", "/calendario/", "/cuotas/sorteos/"):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertEqual(r["Location"], "/", url)
        self.assertTrue(Actividad.objects.filter(usuario=self.profe, tipo="sin_permiso").exists())

    def test_ver_sin_editar(self):
        self.con_permisos(self.profe, cuotas="ver", padron="ver")
        self.client.force_login(self.profe)
        r = self.client.get("/cuotas/")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("Emitir cuotas del mes", r.content.decode())
        self.assertNotIn(">Cobrar<", r.content.decode())
        # Ni aunque mande el formulario a mano.
        self.client.post(f"/cuotas/{self.cuota.pk}/pago/", {"medio": "efectivo"})
        self.assertFalse(Pago.objects.exists())
        h = self.client.get(f"/cuotas/{self.cuota.pk}/pago/").content.decode()
        self.assertIn("no para cobrar", h)

    def test_editar(self):
        self.con_permisos(self.profe, cuotas="editar")
        self.client.force_login(self.profe)
        self.client.post(f"/cuotas/{self.cuota.pk}/pago/", {"medio": "efectivo"})
        self.assertTrue(Pago.objects.exists())

    def test_cada_seccion_cerrada_sin_permiso(self):
        """Con todo en 'nada', ninguna pantalla de sección responde."""
        self.con_permisos(self.profe)
        self.client.force_login(self.profe)
        abiertas = []
        for url in todas_las_urls():
            # Los recordatorios del tablero quedan para los profes a propósito.
            if url.startswith(("/portal/", "/salir/", "/cambiar-clave/", "/recuperar/", "/calendario/recordatorios/")) \
                    or url in ("/", "/avisos/"):
                continue
            r = self.client.get(url)
            if r.status_code == 200:
                abiertas.append(url)
        self.assertEqual(abiertas, [])

    def test_el_menu_muestra_lo_permitido(self):
        self.con_permisos(self.profe, caja="ver")
        self.client.force_login(self.profe)
        h = self.client.get("/").content.decode()
        self.assertIn("Administración", h)
        self.assertNotIn(">Cobranza<", h.replace(" ", "").replace("\n", ""))
        self.assertNotIn("/padron/", h.split("<main")[0])

    def test_el_profe_toma_asistencia_solo_de_su_categoria(self):
        from apps.core.models import Categoria

        otra = Categoria.objects.create(temporada=self.temporada, nombre="Mayores")
        self.client.force_login(self.profe)
        self.assertEqual(self.client.get(f"/asistencia/{self.categoria.pk}/").status_code, 200)
        self.assertEqual(self.client.get(f"/asistencia/{otra.pk}/").status_code, 404)


class StaffYContrasenia(Base):
    def test_solo_la_duenia_maneja_usuarios_y_ve_la_actividad(self):
        sub = get_user_model().objects.create_user("vocal", "", "x", rol="subcomision")
        self.client.force_login(sub)
        for url in ("/staff/", "/staff/nuevo/", "/actividad/", "/administracion/copia-de-seguridad/"):
            self.assertEqual(self.client.get(url)["Location"], "/", url)
        self.assertNotIn("/actividad/", self.client.get("/").content.decode())

    def test_alta_con_contrasenia_provisoria(self):
        self.client.force_login(self.duenia)
        r = self.client.post("/staff/nuevo/", datos_staff(perm_padron="nada"))
        self.assertRedirects(r, "/staff/")
        laura = get_user_model().objects.get(username="laura.gomez")
        self.assertTrue(laura.debe_cambiar_clave)
        self.assertEqual(laura.nivel("cuotas"), "editar")
        self.assertEqual(laura.nivel("padron"), "nada")

        # Entra con la provisoria y no puede hacer nada hasta cambiarla.
        self.client.logout()
        self.client.post("/entrar/", {"username": "laura.gomez", "password": CLAVE})
        self.assertRedirects(self.client.get("/cuotas/"), "/cambiar-clave/")
        r = self.client.post("/cambiar-clave/", {
            "old_password": CLAVE, "new_password1": "Mi-Clave-Propia-7", "new_password2": "Mi-Clave-Propia-7",
        })
        self.assertRedirects(r, "/")
        self.assertEqual(self.client.get("/cuotas/").status_code, 200)
        laura.refresh_from_db()
        self.assertFalse(laura.debe_cambiar_clave)

    def test_la_provisoria_tiene_que_ser_buena(self):
        self.client.force_login(self.duenia)
        self.client.post("/staff/nuevo/", datos_staff(clave_provisoria="12345678"))
        self.assertFalse(get_user_model().objects.filter(username="laura.gomez").exists())

    def test_sacar_un_permiso_rige_al_instante(self):
        self.client.force_login(self.duenia)
        self.client.post("/staff/nuevo/", datos_staff())
        laura = get_user_model().objects.get(username="laura.gomez")
        laura.debe_cambiar_clave = False
        laura.save()
        otro = self.client_class()
        otro.force_login(laura)
        self.assertEqual(otro.get("/administracion/").status_code, 200)
        datos = datos_staff(clave_provisoria="", perm_caja="nada", habilitado="on")
        self.client.post(f"/staff/{laura.pk}/editar/", datos)
        self.assertEqual(otro.get("/administracion/")["Location"], "/")

    def test_editar_a_la_duenia_no_pide_permisos(self):
        self.client.force_login(self.duenia)
        r = self.client.post(f"/staff/{self.duenia.pk}/editar/", {
            "first_name": "Vale", "last_name": "Admin", "dni": "28999888", "username": "duenia", "email": "", "rol": "subcomision",
            "cargo": "", "telefono": "", "habilitado": "on", "clave_provisoria": "",
        })
        self.assertRedirects(r, "/staff/")


class RegistroDeActividad(Base):
    def test_anota_cobros_anulaciones_descargas_e_ingresos(self):
        tesorera = get_user_model().objects.create_user("teso", "", CLAVE, rol="tesoreria", first_name="Ana")
        self.client.post("/entrar/", {"username": "teso", "password": "equivocada"})
        self.client.post("/entrar/", {"username": "teso", "password": CLAVE})
        self.client.post(f"/cuotas/{self.cuota.pk}/pago/", {"medio": "efectivo"})
        pago = Pago.objects.get()
        self.client.post(f"/cuotas/pago/{pago.pk}/anular/", {"motivo": ""})  # error: no se anota
        self.client.post(f"/cuotas/pago/{pago.pk}/anular/", {"motivo": "Cargado dos veces"})
        self.client.get(f"/cuotas/pago/{pago.pk}/recibo.pdf")

        acciones = list(Actividad.objects.order_by("cuando", "pk").values_list("tipo", "accion", "detalle", "quien"))
        tipos = [a[0] for a in acciones]
        self.assertEqual(tipos[:2], ["fallido", "ingreso"])
        self.assertIn(("cambio", "Registró un cobro", str(self.cuota), "teso"), acciones)
        anulaciones = [a for a in acciones if a[1] == "Anuló un pago"]
        self.assertEqual(len(anulaciones), 1, "El intento sin motivo no cuenta")
        self.assertEqual(anulaciones[0][2], str(pago))
        self.assertTrue(any(a[1] == "Descargó un recibo" for a in acciones))
        self.assertTrue(all(a[3] == "teso" for a in acciones))
        self.assertEqual(Actividad.objects.filter(usuario=tesorera).count(), len(acciones))

    def test_un_formulario_con_errores_no_se_anota(self):
        self.client.force_login(self.duenia)
        self.client.post("/staff/nuevo/", datos_staff(clave_provisoria="123"))
        self.assertFalse(Actividad.objects.filter(accion="Creó un usuario").exists())

    def test_la_pantalla_de_actividad(self):
        self.client.force_login(self.duenia)
        self.client.get("/padron/exportar/")
        r = self.client.get("/actividad/")
        self.assertContains(r, "Descargó el padrón completo")
        r = self.client.get(f"/actividad/?usuario={self.profe.pk}")
        self.assertNotContains(r, "Descargó el padrón completo")



class DniEnStaff(Base):
    def test_dni_obligatorio_solo_numeros_y_sin_repetir(self):
        self.client.force_login(self.duenia)
        self.client.post("/staff/nuevo/", datos_staff(dni=""))
        self.assertFalse(get_user_model().objects.filter(username="laura.gomez").exists())
        self.client.post("/staff/nuevo/", datos_staff())
        self.assertEqual(get_user_model().objects.get(username="laura.gomez").dni, "30111222")
        r = self.client.post("/staff/nuevo/", datos_staff(username="otra", dni="30111222"))
        self.assertContains(r, "Ya hay otra persona de la comisión con ese DNI")
        self.assertContains(self.client.get("/staff/"), "30111222")

    def test_el_jugador_queda_con_su_dni(self):
        from apps.padron.models import Alumno

        self.jugador.dni = "45.111.222"
        self.jugador.save()
        self.client.post("/portal/crear-cuenta/", {
            "dni": "45111222", "fecha_nacimiento": "2012-01-01", "email": "f@example.org",
            "password1": CLAVE, "password2": CLAVE,
        })
        cuenta = get_user_model().objects.get(jugador=self.jugador)
        self.assertEqual((cuenta.dni, cuenta.username), ("45111222", "45111222"))
