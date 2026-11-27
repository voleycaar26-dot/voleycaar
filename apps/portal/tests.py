"""
Portal de jugadores. Lo más importante que se prueba acá: una cuenta de
jugador ve lo suyo y nada más, y nadie crea una cuenta con datos ajenos.
"""

import re
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.core.tests import crear_datos, todas_las_urls
from apps.cuotas.models import Cuota, Pago
from apps.medico.models import AptoEnviado, FichaMedica
from apps.padron.models import Alumno

CLAVE = "Voley-Rojas-2026"


def archivo(nombre="comprobante.pdf"):
    return SimpleUploadedFile(nombre, b"%PDF-1.4 comprobante", content_type="application/pdf")


class BasePortal(TestCase):
    def setUp(self):
        cache.clear()
        self.temporada, self.categoria, (self.jugador, self.otro) = crear_datos()
        self.jugador.dni = "45.111.222"  # con puntos, como a veces se carga
        self.jugador.save()
        hoy = timezone.localdate()
        self.cuota = Cuota.objects.create(
            inscripcion=self.jugador.inscripciones.get(), periodo=hoy.replace(day=1),
            monto=Decimal("15000"), vencimiento=hoy.replace(day=1) + timedelta(days=40),
        )
        self.cuota_otro = Cuota.objects.create(
            inscripcion=self.otro.inscripciones.get(), periodo=hoy.replace(day=1),
            monto=Decimal("15000"), vencimiento=hoy.replace(day=1) + timedelta(days=40),
        )

    def tearDown(self):
        for p in Pago.objects.exclude(archivo=""):
            p.archivo.delete(save=False)
        for a in AptoEnviado.objects.all():
            a.archivo.delete(save=False)

    def registrar(self, **extra):
        datos = {"dni": "45111222", "fecha_nacimiento": "2012-01-01", "email": "familia@example.org",
                 "password1": CLAVE, "password2": CLAVE}
        datos.update(extra)
        return self.client.post("/portal/crear-cuenta/", datos)

    def cuenta(self):
        self.registrar()
        return get_user_model().objects.get(jugador=self.jugador)


@override_settings(ALLOWED_HOSTS=["*"])
class Registro(BasePortal):
    def test_crea_la_cuenta_con_contrasenia_y_entra(self):
        r = self.registrar()
        self.assertRedirects(r, "/portal/")
        usuario = get_user_model().objects.get(jugador=self.jugador)
        self.assertEqual((usuario.username, usuario.rol), ("45111222", "jugador"))
        self.assertTrue(usuario.check_password(CLAVE))
        self.assertNotEqual(usuario.password, CLAVE, "Se guarda cifrada")

        # La próxima vez entra con DNI y contraseña, y va directo al portal.
        self.client.logout()
        r = self.client.post("/entrar/", {"username": "45111222", "password": CLAVE})
        self.assertEqual(r["Location"], "/portal/")

    def test_la_contrasenia_es_obligatoria_y_tiene_que_ser_buena(self):
        for p1, p2 in (("", ""), ("12345678", "12345678"), ("corta1", "corta1"),
                       ("45111222a", "45111222a"), (CLAVE, CLAVE + "x")):
            r = self.registrar(password1=p1, password2=p2)
            self.assertEqual(r.status_code, 200, p1)
        self.assertFalse(get_user_model().objects.filter(rol="jugador").exists())

    def test_el_correo_es_obligatorio(self):
        r = self.registrar(email="")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(get_user_model().objects.filter(rol="jugador").exists())

    def test_con_fecha_equivocada_no_dice_si_el_dni_existe(self):
        r = self.registrar(fecha_nacimiento="2011-01-01")
        r2 = self.registrar(dni="99999999")
        self.assertContains(r, "no coinciden")
        self.assertContains(r2, "no coinciden")
        self.assertFalse(get_user_model().objects.filter(rol="jugador").exists())

    def test_limita_los_intentos(self):
        for _ in range(8):
            self.registrar(fecha_nacimiento="2011-01-01")
        r = self.registrar()  # ahora con los datos bien: igual bloqueado
        self.assertContains(r, "demasiados intentos")
        self.assertFalse(get_user_model().objects.filter(rol="jugador").exists())

    def test_una_sola_cuenta_por_jugador(self):
        self.registrar()
        self.client.logout()
        r = self.registrar(password1="Otra-Clave-99", password2="Otra-Clave-99")
        self.assertContains(r, "ya tiene una cuenta")
        self.assertEqual(get_user_model().objects.filter(rol="jugador").count(), 1)

    def test_un_jugador_de_baja_no_se_registra(self):
        self.jugador.estado = Alumno.Estado.BAJA
        self.jugador.save()
        self.assertContains(self.registrar(), "no coinciden")


@override_settings(ALLOWED_HOSTS=["*"])
class SoloLoSuyo(BasePortal):
    def setUp(self):
        super().setUp()
        self.usuario = self.cuenta()
        self.client.force_login(self.usuario)

    def test_no_entra_a_ninguna_otra_pantalla(self):
        abiertas = []
        for url in todas_las_urls():
            if url.startswith(("/portal/", "/salir/")):
                continue
            r = self.client.get(url)
            if r.status_code == 200 or (r.status_code == 302 and r["Location"] != "/portal/"):
                abiertas.append(f"{url} -> {r.status_code} {r.get('Location', '')}")
        self.assertEqual(abiertas, [], "Un jugador solo puede estar en el portal")

    def test_ve_sus_cuotas_y_no_datos_clinicos(self):
        FichaMedica.objects.create(
            alumno=self.jugador, fecha_emision=date(2026, 3, 1), fecha_vencimiento=date(2099, 3, 1),
            alergias="Penicilina",
        )
        h = self.client.get("/portal/").content.decode()
        self.assertIn("Hola, " + self.jugador.nombre, h)
        self.assertIn("15000", h)
        self.assertNotIn("Penicilina", h)
        self.assertNotIn(self.otro.nombre, h)

    def test_no_baja_el_recibo_de_otro(self):
        ajeno = Pago.objects.create(cuota=self.cuota_otro, monto=Decimal("15000"))
        self.assertEqual(self.client.get(f"/portal/recibo/{ajeno.pk}.pdf").status_code, 404)
        propio = Pago.objects.create(cuota=self.cuota, monto=Decimal("15000"))
        self.assertIn(self.client.get(f"/portal/recibo/{propio.pk}.pdf").status_code, (200, 503))

    def test_la_comision_no_usa_el_portal(self):
        self.client.force_login(get_user_model().objects.create_superuser("jefa", "", "x"))
        self.assertEqual(self.client.get("/portal/")["Location"], "/")


@override_settings(ALLOWED_HOSTS=["*"])
class SubirPago(BasePortal):
    def setUp(self):
        super().setUp()
        self.usuario = self.cuenta()
        self.client.force_login(self.usuario)

    def test_cuenta_al_instante_con_la_fecha_de_hoy(self):
        r = self.client.post("/portal/pagar/", {
            "cuotas": [self.cuota.pk], "medio": "transferencia", "numero_operacion": "OP-77",
            "archivo": archivo(), "fecha": "2020-01-01",  # intento de elegir fecha: se ignora
        })
        self.assertRedirects(r, "/portal/")
        pago = Pago.objects.get()
        self.assertEqual(pago.fecha, timezone.localdate(), "La fecha es la de hoy, no la que mandan")
        self.assertEqual((pago.monto, pago.origen, pago.comprobante), (Decimal("15000"), "portal", "OP-77"))
        self.assertEqual(self.cuota.saldo, 0, "La cuota queda paga al instante")

        # Tesorería ve el comprobante; otro jugador no puede pedirlo.
        self.client.force_login(get_user_model().objects.create_user("teso", "", "x", rol="tesoreria"))
        r = self.client.get(f"/cuotas/pago/{pago.pk}/comprobante/")
        self.assertEqual((r.status_code, r.content), (200, b"%PDF-1.4 comprobante"))
        h = self.client.get(f"/cuotas/{self.cuota.pk}/pago/").content.decode()
        self.assertIn("Cargado por el jugador", h)

    def test_no_se_paga_en_efectivo_ni_sin_comprobante(self):
        self.client.post("/portal/pagar/", {"cuotas": [self.cuota.pk], "medio": "efectivo", "archivo": archivo()})
        self.client.post("/portal/pagar/", {"cuotas": [self.cuota.pk], "medio": "transferencia"})
        self.client.post("/portal/pagar/", {"cuotas": [self.cuota.pk], "medio": "transferencia",
                                            "archivo": SimpleUploadedFile("virus.exe", b"MZ")})
        self.assertFalse(Pago.objects.exists())

    def test_no_paga_la_cuota_de_otro(self):
        self.client.post("/portal/pagar/", {"cuotas": [self.cuota_otro.pk], "medio": "transferencia",
                                            "archivo": archivo()})
        self.assertFalse(Pago.objects.exists())

    def test_varias_cuotas_un_solo_comprobante(self):
        otra = Cuota.objects.create(
            inscripcion=self.jugador.inscripciones.get(), periodo=date(2026, 1, 1),
            monto=Decimal("15000"), vencimiento=date(2026, 1, 10),
        )
        self.client.post("/portal/pagar/", {"cuotas": [self.cuota.pk, otra.pk], "medio": "mercadopago",
                                            "archivo": archivo()})
        pagos = list(Pago.objects.all())
        self.assertEqual(len(pagos), 2)
        self.assertEqual(len({p.lote for p in pagos}), 1)
        self.assertEqual(len({p.archivo.name for p in pagos}), 1)

    def test_libre_deuda(self):
        Cuota.objects.create(
            inscripcion=self.jugador.inscripciones.get(), periodo=date(2026, 1, 1),
            monto=Decimal("15000"), vencimiento=date(2026, 1, 10),
        )
        self.assertEqual(self.client.get("/portal/libre-deuda.pdf")["Location"], "/portal/")
        Pago.objects.create(cuota=Cuota.objects.get(periodo=date(2026, 1, 1),
                                                    inscripcion__alumno=self.jugador), monto=Decimal("15000"))
        self.assertIn(self.client.get("/portal/libre-deuda.pdf").status_code, (200, 503))


@override_settings(ALLOWED_HOSTS=["*"])
class AptoYCuenta(BasePortal):
    def setUp(self):
        super().setUp()
        self.usuario = self.cuenta()
        self.jefa = get_user_model().objects.create_superuser("jefa", "", "x")

    def test_manda_el_apto_y_la_subcomision_lo_aprueba(self):
        self.client.force_login(self.usuario)
        self.client.post("/portal/apto/", {"archivo": archivo("apto.pdf"), "comentario": "De la clínica"})
        enviado = AptoEnviado.objects.get()
        self.assertEqual(enviado.estado, "pendiente")
        self.assertIsNone(self.jugador.ficha_medica_actual, "Hasta que se revise, no hay apto")

        self.client.force_login(self.jefa)
        self.assertContains(self.client.get("/"), "Aptos pendientes de aprobación")
        r = self.client.get(f"/medico/apto-enviado/{enviado.pk}/")
        self.assertEqual(r.content, b"%PDF-1.4 comprobante")
        self.client.post(f"/medico/jugador/{self.jugador.pk}/cargar/", {
            "apto_enviado": enviado.pk, "apto": "on", "fecha_emision": "2026-03-01",
            "fecha_vencimiento": "2099-03-01", "profesional": "Dra. Pérez", "grupo_sanguineo": FichaMedica.GrupoSanguineo.DESCONOCIDO,
        })
        enviado.refresh_from_db()
        ficha = self.jugador.fichas_medicas.get()
        self.assertEqual(enviado.estado, "aprobado")
        self.assertEqual(enviado.ficha, ficha)
        self.assertTrue(ficha.apto)
        self.assertEqual(ficha.archivo_original.name, enviado.archivo.name, "El certificado queda adjunto")

    def test_revisar_y_marcar_no_apto(self):
        self.client.force_login(self.usuario)
        self.client.post("/portal/apto/", {"archivo": archivo("apto.pdf")})
        enviado = AptoEnviado.objects.get()
        self.client.force_login(self.jefa)
        self.client.post(f"/medico/jugador/{self.jugador.pk}/cargar/", {
            "apto_enviado": enviado.pk, "fecha_emision": "2026-03-01",
            "fecha_vencimiento": "2099-03-01", "grupo_sanguineo": FichaMedica.GrupoSanguineo.DESCONOCIDO,
        })
        self.assertFalse(self.jugador.fichas_medicas.get().apto, "Sin tildar 'apto', queda no apto")

    def test_rechazo_con_motivo_que_ve_el_jugador(self):
        self.client.force_login(self.usuario)
        self.client.post("/portal/apto/", {"archivo": archivo("apto.pdf")})
        enviado = AptoEnviado.objects.get()
        self.client.force_login(self.jefa)
        self.client.post(f"/medico/apto-enviado/{enviado.pk}/rechazar/", {"motivo": "No se lee la firma"})
        self.client.force_login(self.usuario)
        self.assertContains(self.client.get("/portal/"), "No se lee la firma")

    def test_otro_jugador_no_ve_el_apto(self):
        self.client.force_login(self.usuario)
        self.client.post("/portal/apto/", {"archivo": archivo("apto.pdf")})
        self.assertEqual(self.client.get(f"/medico/apto-enviado/{AptoEnviado.objects.get().pk}/")["Location"], "/portal/")

    def test_dar_de_baja_la_cuenta(self):
        jugador_cliente = self.client_class()
        jugador_cliente.force_login(self.usuario)
        self.client.force_login(self.jefa)
        self.assertContains(self.client.get(self.jugador.get_absolute_url()), "Dar de baja la cuenta")
        self.client.post(f"/portal/desvincular/{self.jugador.pk}/")
        # La sesión abierta del jugador se corta en el próximo clic.
        self.assertTrue(jugador_cliente.get("/portal/")["Location"].startswith("/entrar/"))
        # Y puede volver a registrarse.
        self.client.logout()
        self.assertRedirects(self.registrar(), "/portal/")


@override_settings(ALLOWED_HOSTS=["*"], CORREO_CONFIGURADO=True)
class RecuperarContrasenia(BasePortal):
    def setUp(self):
        super().setUp()
        self.usuario = self.cuenta()
        self.client.logout()

    def pedir(self, email="familia@example.org"):
        return self.client.post("/recuperar/", {"email": email}, HTTP_HOST="voley.club.ar")

    def test_llega_el_mail_y_cambia_la_contrasenia(self):
        from django.core import mail

        r = self.pedir()
        self.assertRedirects(r, "/recuperar/enviado/", fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        cuerpo = mail.outbox[0].body
        self.assertIn("Tu usuario para entrar es: 45111222", cuerpo)
        link = re.search(r"https?://\S+", cuerpo).group(0)
        self.assertIn("voley.club.ar/recuperar/", link, "Con la dirección real, no example.com")
        self.assertNotIn("example.com", cuerpo)

        ruta = link.split("voley.club.ar", 1)[1]
        r = self.client.get(ruta)  # Django pasa el token a la sesión y redirige
        r = self.client.post(r["Location"], {"new_password1": "Nueva-Clave-77", "new_password2": "Nueva-Clave-77"})
        self.assertRedirects(r, "/recuperar/listo/")
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password("Nueva-Clave-77"))

        # El link sirve una sola vez.
        r = self.client.get(ruta, follow=True)
        self.assertContains(r, "Este link ya no sirve")

    def test_un_correo_desconocido_no_se_distingue(self):
        from django.core import mail

        r = self.pedir("nadie@example.org")
        self.assertRedirects(r, "/recuperar/enviado/", fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 0)

    def test_limite_de_pedidos(self):
        from django.core import mail

        for _ in range(7):
            self.pedir()
        self.assertEqual(len(mail.outbox), 5)

    def test_cuenta_dada_de_baja_no_recibe(self):
        from django.core import mail

        self.usuario.is_active = False
        self.usuario.save()
        self.pedir()
        self.assertEqual(len(mail.outbox), 0)

    @override_settings(CORREO_CONFIGURADO=False)
    def test_sin_correo_configurado_avisa(self):
        from django.core import mail

        self.assertContains(self.client.get("/recuperar/"), "no tiene configurado el envío")
        self.pedir()
        self.assertEqual(len(mail.outbox), 0)

    def test_cargar_correo_desde_el_portal(self):
        self.usuario.email = ""
        self.usuario.save()
        self.client.force_login(self.usuario)
        self.assertContains(self.client.get("/portal/"), "Cargá un correo")
        self.client.post("/portal/correo/", {"email": "nuevo@example.org"})
        self.usuario.refresh_from_db()
        self.assertEqual(self.usuario.email, "nuevo@example.org")


@override_settings(ALLOWED_HOSTS=["*"])
class VistaPrevia(BasePortal):
    def test_la_subcomision_ve_el_portal_de_un_jugador(self):
        self.client.force_login(get_user_model().objects.create_superuser("jefa", "", "x"))
        r = self.client.get(f"/portal/vista-previa/{self.jugador.pk}/")
        self.assertContains(r, "Vista previa")
        self.assertContains(r, "Hola, " + self.jugador.nombre)
        self.assertContains(r, "Volver a la ficha")
        self.assertNotContains(r, 'action="/salir/"', msg_prefix="No ofrece cerrar la sesión de la comisión")
        self.assertContains(self.client.get(self.jugador.get_absolute_url()), "Ver su portal")

    def test_ni_profe_ni_jugador(self):
        self.client.force_login(get_user_model().objects.create_user("profe", "", "x", rol="profesor"))
        self.assertEqual(self.client.get(f"/portal/vista-previa/{self.jugador.pk}/").status_code, 302)
        self.client.logout()
        self.client.force_login(self.cuenta())
        r = self.client.get(f"/portal/vista-previa/{self.otro.pk}/", follow=True)
        self.assertNotContains(r, "Hola, " + self.otro.nombre)

    def test_crear_cuenta_con_la_sesion_de_la_comision_abierta(self):
        self.client.force_login(get_user_model().objects.create_superuser("jefa", "", "x"))
        r = self.client.get("/portal/crear-cuenta/")
        self.assertContains(r, "Tenés abierta la sesión")


@override_settings(ALLOWED_HOSTS=["*"])
class StaffNoTocaCuentasDeJugador(BasePortal):
    def test_staff(self):
        cuenta = self.cuenta()
        self.client.force_login(get_user_model().objects.create_superuser("jefa", "", "x"))
        h = self.client.get("/staff/nuevo/").content.decode()
        self.assertNotIn('value="jugador"', h)
        self.assertEqual(self.client.get(f"/staff/{cuenta.pk}/editar/").status_code, 404)
        self.assertNotIn(cuenta.username, self.client.get("/staff/").content.decode())


@override_settings(ALLOWED_HOSTS=["*"])
class GoogleNoAbreElPortal(BasePortal):
    def test_google_con_el_correo_de_una_cuenta_de_jugador(self):
        from unittest import mock

        from django.core.exceptions import PermissionDenied
        from django.test import RequestFactory

        from apps.usuarios.adapters import AdapterGoogleCerrado

        self.cuenta()  # registrada con familia@example.org
        login = mock.Mock(is_existing=False)
        login.account.extra_data = {"email": "familia@example.org"}
        pedido = RequestFactory().get("/")
        pedido.session = self.client.session
        pedido._messages = mock.Mock()
        with self.assertRaises(PermissionDenied):
            AdapterGoogleCerrado().pre_social_login(pedido, login)
        login.connect.assert_not_called()

        # Y un miembro de la comisión puede tener el mismo correo.
        staff = get_user_model().objects.create_user("papa", "familia@example.org", "x", rol="subcomision")
        AdapterGoogleCerrado().pre_social_login(pedido, login)
        login.connect.assert_called_once_with(pedido, staff)



@override_settings(ALLOWED_HOSTS=["*"])
class TableroYCampanita(BasePortal):
    def setUp(self):
        super().setUp()
        self.usuario = self.cuenta()
        self.client.force_login(self.usuario)
        self.client.post("/portal/pagar/", {"cuotas": [self.cuota.pk], "medio": "transferencia", "archivo": archivo()})
        self.client.post("/portal/apto/", {"archivo": archivo("apto.pdf")})
        self.pago = Pago.objects.get()
        U = get_user_model()
        self.jefa = U.objects.create_superuser("jefa", "", "x")
        self.teso = U.objects.create_user("teso", "", "x", rol="tesoreria")
        self.profe = U.objects.create_user("profe", "", "x", rol="profesor")

    def test_tablero_de_la_subcomision(self):
        self.client.force_login(self.jefa)
        h = self.client.get("/").content.decode()
        self.assertIn("Pagos pendientes de revisión (1)", h)
        self.assertIn("Aptos pendientes de aprobación (1)", h)
        self.assertIn(f"/cuotas/pago/{self.pago.pk}/comprobante/", h)

    def test_tesoreria_ve_pagos_y_no_aptos(self):
        self.client.force_login(self.teso)
        h = self.client.get("/").content.decode()
        self.assertIn("Pagos pendientes de revisión", h)
        self.assertNotIn("Aptos pendientes de aprobación", h)

    def test_el_profe_no_ve_nada_de_plata(self):
        from apps.core.avisos import avisos

        self.client.force_login(self.profe)
        h = self.client.get("/").content.decode()
        self.assertNotIn("Pagos pendientes", h)
        self.assertFalse([a for a in avisos(self.profe) if "pago" in a["titulo"] or "cuota" in a["titulo"]])

    def test_revisado_saca_el_aviso(self):
        from apps.core.avisos import avisos

        self.client.force_login(self.teso)
        antes = len(avisos(self.teso))
        self.assertTrue(any("sin revisar" in a["titulo"] for a in avisos(self.teso)))
        r = self.client.post(f"/cuotas/pago/{self.pago.pk}/revisado/", {"volver": "/"})
        self.assertEqual(r["Location"], "/")
        self.assertEqual(len(avisos(self.teso)), antes - 1)
        self.assertNotIn("Pagos pendientes de revisión", self.client.get("/").content.decode())
        self.pago.refresh_from_db()
        self.assertEqual(self.pago.revisado_por, self.teso)

    def test_no_redirige_afuera(self):
        self.client.force_login(self.teso)
        r = self.client.post(f"/cuotas/pago/{self.pago.pk}/revisado/", {"volver": "https://otro-sitio.com/"})
        self.assertEqual(r["Location"], f"/cuotas/{self.cuota.pk}/pago/")

    def test_la_campanita_cuenta_y_lleva_a_avisos(self):
        self.client.force_login(self.jefa)
        h = self.client.get("/").content.decode()
        self.assertIn('href="/avisos/"', h)
        r = self.client.get("/avisos/")
        self.assertContains(r, f"Apto médico de {self.jugador} para aprobar")
        self.assertContains(r, "1 pago cargado por jugadores sin revisar")
        from apps.core.avisos import avisos

        self.assertIn(f'<span class="cuenta">{len(avisos(self.jefa))}</span>', h)
