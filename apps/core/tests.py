"""
Pruebas de lo que no puede romperse sin que nadie se entere.

Correr con:  python manage.py test
"""

import re
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import URLResolver, get_resolver

from apps.core.models import Categoria, Temporada
from apps.cuotas.models import Cuota, Pago
from apps.padron.models import Alumno, Inscripcion

# Las únicas pantallas que se pueden abrir sin usuario.
PUBLICAS = ("entrar/", "accounts/", "admin/", "static/", "media/", "__", "portal/crear-cuenta/", "recuperar/")


def todas_las_urls():
    def recorrer(resolver, prefijo=""):
        for patron in resolver.url_patterns:
            if isinstance(patron, URLResolver):
                yield from recorrer(patron, prefijo + str(patron.pattern))
            else:
                yield prefijo + str(patron.pattern)

    for url in recorrer(get_resolver()):
        url = url.lstrip("^").rstrip("$")
        if url.startswith(PUBLICAS):
            continue
        yield "/" + re.sub(r"<[^>]+>", "1", url)


def crear_datos():
    temporada = Temporada.objects.create(
        nombre="Temporada 2026", anio=2026, activa=True,
        fecha_inicio=date(2026, 3, 1), fecha_fin=date(2026, 12, 15),
    )
    categoria = Categoria.objects.create(
        temporada=temporada, nombre="Sub-15", arancel_mensual=Decimal("15000")
    )
    jugadores = []
    for i in range(2):
        a = Alumno.objects.create(
            nombre=f"Prueba{i}", apellido="Test", dni=f"4000000{i}",
            fecha_nacimiento=date(2012, 1, 1),
        )
        jugadores.append(a)
        Inscripcion.objects.create(alumno=a, categoria=categoria)
    return temporada, categoria, jugadores


@override_settings(ALLOWED_HOSTS=["*"])
class SinUsuarioNoSeVeNada(TestCase):
    """Son datos de menores: sin sesión, ninguna pantalla puede responder."""

    @classmethod
    def setUpTestData(cls):
        crear_datos()

    def test_todas_las_pantallas_piden_usuario(self):
        expuestas = []
        for url in todas_las_urls():
            for metodo in (self.client.get, self.client.post):
                r = metodo(url)
                destino = r.get("Location", "")
                if r.status_code == 200 or r.status_code >= 500 or (
                    r.status_code == 302 and "entrar" not in destino
                    and not destino.startswith("/padron/")  # redirect viejo de /medico/
                ):
                    expuestas.append(f"{metodo.__name__.upper()} {url} -> {r.status_code}")
        self.assertEqual(expuestas, [], "Pantallas que responden sin usuario")


@override_settings(ALLOWED_HOSTS=["*"])
class TotalesDeCobranza(TestCase):
    def test_una_cuota_pagada_en_dos_partes_no_cuenta_doble(self):
        _, categoria, jugadores = crear_datos()
        periodo = date(2026, 8, 1)
        cuotas = [
            Cuota.objects.create(
                inscripcion=a.inscripciones.get(), periodo=periodo,
                monto=Decimal("15000"), vencimiento=date(2026, 8, 10),
            )
            for a in jugadores
        ]
        Pago.objects.create(cuota=cuotas[0], monto=Decimal("10000"))
        Pago.objects.create(cuota=cuotas[0], monto=Decimal("5000"))

        emitido, cobrado = Cuota.objects.con_saldo().totales()
        self.assertEqual(emitido, Decimal("30000"))
        self.assertEqual(cobrado, Decimal("15000"))

        admin = get_user_model().objects.create_superuser("jefa", "", "x")
        self.client.force_login(admin)
        r = self.client.get("/cuotas/")
        self.assertEqual(r.context["emitido"], Decimal("30000"))
        self.assertEqual(r.context["adeudado"], Decimal("15000"))


@override_settings(ALLOWED_HOSTS=["*"])
class CobroAnulacionYRecibos(TestCase):
    def setUp(self):
        from apps.padron.models import Tutor

        _, self.categoria, jugadores = crear_datos()
        self.jugador = jugadores[0]
        Tutor.objects.create(
            alumno=self.jugador, nombre="Marta", apellido="Test", vinculo="madre",
            telefono="02474 15-123456", es_contacto_principal=True,
        )
        self.cuotas = [
            Cuota.objects.create(
                inscripcion=self.jugador.inscripciones.get(), periodo=date(2026, m, 1),
                monto=Decimal("15000"), vencimiento=date(2026, m, 10),
            )
            for m in (7, 8, 9)
        ]
        self.admin = get_user_model().objects.create_superuser("jefa", "", "x")
        self.client.force_login(self.admin)

    def test_anular_un_pago_devuelve_el_saldo_y_no_lo_borra(self):
        pago = Pago.objects.create(cuota=self.cuotas[0], monto=Decimal("15000"))
        sin_motivo = self.client.post(f"/cuotas/pago/{pago.pk}/anular/", {"motivo": ""})
        self.assertEqual(sin_motivo.status_code, 302)
        pago.refresh_from_db()
        self.assertFalse(pago.anulado, "Sin motivo no se tiene que poder anular")

        self.client.post(f"/cuotas/pago/{pago.pk}/anular/", {"motivo": "cargado dos veces"})
        pago.refresh_from_db()
        self.assertTrue(pago.anulado)
        self.assertEqual(pago.anulado_por, self.admin)
        self.assertEqual(self.cuotas[0].saldo, Decimal("15000"))
        self.assertEqual(Cuota.objects.filter(pk=self.cuotas[0].pk).totales()[1], Decimal("0"))
        self.assertEqual(Cuota.objects.con_saldo().get(pk=self.cuotas[0].pk)._saldo, Decimal("15000"))

    def test_cobrar_varios_meses_en_un_solo_recibo(self):
        r = self.client.post(
            f"/cuotas/jugador/{self.jugador.pk}/cobrar/",
            {"cuotas": [self.cuotas[0].pk, self.cuotas[1].pk], "medio": "efectivo"},
        )
        self.assertEqual(r.status_code, 302)
        pagos = Pago.objects.filter(cuota__in=self.cuotas[:2])
        self.assertEqual(pagos.count(), 2)
        self.assertEqual(len({p.lote for p in pagos}), 1, "Tienen que compartir recibo")
        self.assertEqual(self.cuotas[2].saldo, Decimal("15000"), "Septiembre no se marcó")

        pdf = self.client.get(f"/cuotas/pago/{pagos.first().pk}/recibo.pdf")
        if pdf.status_code != 503:  # sin WeasyPrint no hay PDF, y está bien
            self.assertEqual(pdf["Content-Type"], "application/pdf")

    def test_no_se_paga_en_partes(self):
        self.client.post(f"/cuotas/{self.cuotas[0].pk}/pago/", {"monto": "100", "medio": "efectivo"})
        self.assertEqual(Pago.objects.get().monto, Decimal("15000"), "Se cobra la cuota completa")
        self.client.post(f"/cuotas/{self.cuotas[0].pk}/pago/", {"monto": "100", "medio": "efectivo"})
        self.assertEqual(Pago.objects.count(), 1, "Una cuota paga no se cobra de nuevo")

    def test_medio_de_pago_invalido_se_rechaza(self):
        self.client.post(f"/cuotas/{self.cuotas[0].pk}/pago/", {"monto": "100", "medio": "bitcoin"})
        self.assertFalse(Pago.objects.exists())

    def test_whatsapp_al_tutor_con_toda_la_deuda(self):
        from urllib.parse import unquote

        from apps.cuotas.whatsapp import link_recordatorio

        link = unquote(link_recordatorio(self.jugador, Cuota.objects.impagas().order_by("periodo")))
        self.assertTrue(link.startswith("https://wa.me/5492474123456?"), link)
        self.assertIn("Hola Marta", link)
        self.assertIn("julio 2026, agosto 2026 y setiembre 2026", link)
        self.assertIn("$45000", link)

    def test_el_profesor_no_ve_cobros_ni_recibos(self):
        profe = get_user_model().objects.create_user("profe", "", "x", rol="profesor")
        pago = Pago.objects.create(cuota=self.cuotas[0], monto=Decimal("15000"))
        self.client.force_login(profe)
        for url in (f"/cuotas/pago/{pago.pk}/recibo.pdf", f"/cuotas/jugador/{self.jugador.pk}/cobrar/"):
            self.assertEqual(self.client.get(url).status_code, 302, url)


class NumerosDeWhatsApp(TestCase):
    def test_saca_el_cero_y_el_quince(self):
        from apps.cuotas.whatsapp import numero_wa

        casos = {
            "02474 15-123456": "5492474123456",
            "(02474) 15 123456": "5492474123456",
            "2474-15-123456": "5492474123456",
            "247415123456": "5492474123456",
            "011 15 2345-6789": "5491123456789",
            "1123456789": "5491123456789",
            "2474123456": "5492474123456",
            "+54 9 2474 123456": "5492474123456",
            "+54 2474 15 123456": "5492474123456",
            "": "",
        }
        for entrada, esperado in casos.items():
            self.assertEqual(numero_wa(entrada), esperado, entrada)


@override_settings(ALLOWED_HOSTS=["*"])
class LibreDeuda(TestCase):
    def setUp(self):
        _, _, jugadores = crear_datos()
        self.jugador = jugadores[0]
        self.inscripcion = self.jugador.inscripciones.get()
        self.client.force_login(get_user_model().objects.create_superuser("jefa", "", "x"))
        self.url = f"/cuotas/jugador/{self.jugador.pk}/libre-deuda.pdf"

    def cuota(self, mes, vence):
        return Cuota.objects.create(
            inscripcion=self.inscripcion, periodo=date(2026, mes, 1),
            monto=Decimal("15000"), vencimiento=vence,
        )

    def test_con_deuda_vencida_no_se_emite(self):
        self.cuota(8, date(2020, 8, 10))
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r["Location"], self.jugador.get_absolute_url())

    def test_al_dia_se_emite(self):
        pagada = self.cuota(8, date(2020, 8, 10))
        Pago.objects.create(cuota=pagada, monto=Decimal("15000"))
        self.cuota(9, date(2099, 9, 10))  # emitida pero no vencida: no es deuda
        r = self.client.get(self.url)
        self.assertIn(r.status_code, (200, 503))  # 503 = sin WeasyPrint
        if r.status_code == 200:
            self.assertEqual(r["Content-Type"], "application/pdf")

    def test_un_pago_anulado_vuelve_a_ser_deuda(self):
        pagada = self.cuota(8, date(2020, 8, 10))
        Pago.objects.create(cuota=pagada, monto=Decimal("15000"), anulado_en="2026-08-11T10:00Z")
        self.assertEqual(self.client.get(self.url).status_code, 302)


@override_settings(ALLOWED_HOSTS=["*"])
class RecordatoriosYAdelantos(TestCase):
    def setUp(self):
        from apps.padron.models import Tutor

        self.temporada, self.categoria, (self.con_tel, self.sin_tel) = crear_datos()
        Tutor.objects.create(
            alumno=self.con_tel, nombre="Marta", apellido="Test", vinculo="madre",
            telefono="2474 15 123456",
        )
        for a in (self.con_tel, self.sin_tel):
            Cuota.objects.create(
                inscripcion=a.inscripciones.get(), periodo=date(2026, 3, 1),
                monto=Decimal("15000"), vencimiento=date(2026, 3, 10),
            )
        self.admin = get_user_model().objects.create_superuser("jefa", "", "x")
        self.client.force_login(self.admin)

    def test_recordar_anota_y_abre_whatsapp(self):
        from apps.cuotas.models import Recordatorio

        r = self.client.get(f"/cuotas/jugador/{self.con_tel.pk}/recordar/")
        self.assertTrue(r["Location"].startswith("https://wa.me/5492474123456?text="))
        aviso = Recordatorio.objects.get()
        self.assertEqual((aviso.alumno, aviso.enviado_por, aviso.deuda),
                         (self.con_tel, self.admin, Decimal("15000")))

    def test_sin_telefono_manda_a_cargarlo(self):
        from apps.cuotas.models import Recordatorio

        r = self.client.get(f"/cuotas/jugador/{self.sin_tel.pk}/recordar/")
        self.assertEqual(r["Location"], f"/padron/{self.sin_tel.pk}/editar/")
        self.assertFalse(Recordatorio.objects.exists())

    def test_la_lista_muestra_a_las_dos(self):
        h = self.client.get("/cuotas/recordatorios/").content.decode()
        self.assertIn(f"/cuotas/jugador/{self.con_tel.pk}/recordar/", h)
        self.assertIn(f"/padron/{self.sin_tel.pk}/editar/", h)

    def test_pagar_por_adelantado(self):
        from datetime import timedelta

        from django.utils import timezone

        from apps.cuotas.views import _meses_adelantables

        # La temporada termina en dos meses, sea cuando sea que corra la prueba.
        hoy = timezone.localdate()
        fin = (hoy.replace(day=1) + timedelta(days=62)).replace(day=1)
        self.temporada.fecha_inicio, self.temporada.fecha_fin = hoy.replace(day=1), fin
        self.temporada.save()

        opciones = _meses_adelantables(self.con_tel)
        self.assertEqual(len(opciones), 3, "Este mes y los dos que siguen")
        primera, ultima = opciones[0], opciones[-1]
        self.assertEqual(ultima["periodo"], fin)

        r = self.client.post(
            f"/cuotas/jugador/{self.con_tel.pk}/cobrar/",
            {"cuotas": [], "adelantar": [primera["clave"], ultima["clave"], "999:" + f"{fin:%Y-%m}"],
             "medio": "transferencia"},
        )
        self.assertEqual(r.status_code, 302)
        adelantadas = Cuota.objects.filter(periodo__in=[primera["periodo"], ultima["periodo"]],
                                           inscripcion__alumno=self.con_tel)
        self.assertEqual(adelantadas.count(), 2, "La clave inventada (999) se ignora")
        self.assertTrue(all(c.saldo == 0 for c in adelantadas))
        self.assertEqual(len({p.lote for p in Pago.objects.all()}), 1, "Un solo recibo")

        # Emitir diciembre después no la duplica ni le cambia el monto.
        self.categoria.arancel_mensual = Decimal("20000")
        self.categoria.save()
        self.client.post("/cuotas/generar/", {"periodo": f"{fin:%Y-%m}", "vencimiento": f"{fin:%Y-%m}-10"})
        diciembre = Cuota.objects.get(inscripcion__alumno=self.con_tel, periodo=fin)
        self.assertEqual(diciembre.monto, Decimal("15000"))
        self.assertEqual(diciembre.saldo, 0)


@override_settings(ALLOWED_HOSTS=["*"])
class SorteoMensual(TestCase):
    """
    Agosto 2026, vence el 10/08:
      Prueba0  pagó el 05/08               → participa
      Prueba1  pagó el 20/08               → tarde
      Prueba2  pagó la mitad               → parcial
      Prueba3  no pagó                     → no pagó
      Prueba4  pagó agosto pero debe julio → deuda anterior
      Prueba5  pagó y el pago se anuló     → no pagó
      Prueba6  exenta                      → exenta
      Prueba7  pagó por adelantado (julio) → participa
    """

    def setUp(self):
        self.temporada, self.categoria, _ = crear_datos()
        Alumno.objects.all().delete()
        self.jugadores = []
        for i in range(8):
            a = Alumno.objects.create(
                nombre=f"Prueba{i}", apellido=f"T{i}", dni=f"3000000{i}",
                fecha_nacimiento=date(2012, 1, 1),
            )
            Inscripcion.objects.create(alumno=a, categoria=self.categoria)
            self.jugadores.append(a)
        self.agosto = date(2026, 8, 1)

        def cuota(a, periodo=None, exenta=False):
            periodo = periodo or self.agosto
            return Cuota.objects.create(
                inscripcion=a.inscripciones.get(), periodo=periodo, monto=Decimal("15000"),
                vencimiento=periodo.replace(day=10), exenta=exenta,
            )

        def pago(c, dia, monto="15000", mes=8, **extra):
            return Pago.objects.create(cuota=c, monto=Decimal(monto), fecha=date(2026, mes, dia), **extra)

        a = self.jugadores
        pago(cuota(a[0]), 5)
        pago(cuota(a[1]), 20)
        pago(cuota(a[2]), 5, "7500")
        cuota(a[3])
        pago(cuota(a[4]), 5)
        cuota(a[4], date(2026, 7, 1))
        pago(cuota(a[5]), 5, anulado_en="2026-08-06T10:00Z")
        cuota(a[6], exenta=True)
        pago(cuota(a[7]), 15, mes=7)
        self.client.force_login(get_user_model().objects.create_superuser("jefa", "", "x"))

    def test_quien_participa_y_por_que_no(self):
        from apps.cuotas.sorteo import evaluar

        participantes, excluidos = evaluar(self.agosto)
        chances = {p["jugador"].nombre: p["chances"] for p in participantes}
        self.assertEqual(chances, {"Prueba7": 10, "Prueba0": 6})  # adelantado / día 5
        motivos = {a.nombre: m for a, m in excluidos}
        self.assertEqual(motivos["Prueba1"], "Pagó el 20/08, después del día 10")
        self.assertEqual(motivos["Prueba2"], "Pagó una parte de la cuota")
        self.assertEqual(motivos["Prueba3"], "No pagó la cuota del mes")
        self.assertEqual(motivos["Prueba4"], "Debe un mes anterior")
        self.assertEqual(motivos["Prueba5"], "No pagó la cuota del mes")
        self.assertEqual(motivos["Prueba6"], "Tiene la cuota exenta")

    def test_armar_y_sortear_una_sola_vez(self):
        from apps.cuotas.models import NumeroSorteo, Sorteo

        r = self.client.post("/cuotas/sorteos/armar/", {
            "periodo": "2026-08", "premio_1": "La cuota de septiembre", "premio_2": "Una remera",
        })
        sorteo = Sorteo.objects.get()
        self.assertEqual(r["Location"], f"/cuotas/sorteos/{sorteo.pk}/")
        self.assertFalse(sorteo.resuelto)

        # 1000 números, proporcionales: Prueba7 (10 chances) y Prueba0 (6) → 625 y 375.
        self.assertEqual(sorteo.numeros.count(), 1000)
        self.assertEqual(set(sorteo.numeros.values_list("numero", flat=True)), set(range(1000)))
        cuantos = {
            a.nombre: NumeroSorteo.objects.filter(sorteo=sorteo, alumno=a).count()
            for a in self.jugadores[:1] + self.jugadores[7:]
        }
        self.assertEqual(cuantos, {"Prueba0": 375, "Prueba7": 625})

        # Armar de nuevo no cambia nada.
        self.client.post("/cuotas/sorteos/armar/", {"periodo": "2026-08", "premio_1": "Otra"})
        self.assertEqual(Sorteo.objects.count(), 1)
        self.assertEqual(Sorteo.objects.get().premio_1, "La cuota de septiembre")

        # Sortear: dos premios, dos ganadores distintas, con su número.
        self.client.post(f"/cuotas/sorteos/{sorteo.pk}/sortear/")
        sorteo.refresh_from_db()
        self.assertTrue(sorteo.resuelto)
        self.assertEqual({sorteo.ganador_1.nombre, sorteo.ganador_2.nombre}, {"Prueba0", "Prueba7"})
        self.assertIsNone(sorteo.ganador_3)
        self.assertEqual(NumeroSorteo.objects.get(sorteo=sorteo, numero=sorteo.numero_1).alumno, sorteo.ganador_1)
        self.assertEqual(sorteo.salieron[-1], sorteo.numero_2)
        self.assertEqual(sorteo.salieron[0], sorteo.numero_1)

        # Sortear de nuevo no cambia el resultado.
        antes = (sorteo.ganador_1, sorteo.numero_1, list(sorteo.salieron))
        for _ in range(3):
            self.client.post(f"/cuotas/sorteos/{sorteo.pk}/sortear/")
        sorteo.refresh_from_db()
        self.assertEqual((sorteo.ganador_1, sorteo.numero_1, sorteo.salieron), antes)

        h = self.client.get(f"/cuotas/sorteos/{sorteo.pk}/").content.decode()
        self.assertIn(f"{sorteo.numero_1:03d}", h)
        self.client.post(f"/cuotas/sorteos/{sorteo.pk}/", {"puesto": "1"})
        sorteo.refresh_from_db()
        self.assertIsNotNone(sorteo.entregado_1)

        anual = self.client.get("/cuotas/sorteos/anual/?anio=2026")
        fila = anual.context["filas"][0]["premios"][0]
        self.assertIn(fila["chances"], (6, 10), "Muestra con cuántas chances ganó")
        anual = anual.content.decode()
        self.assertIn(f"{sorteo.numero_1:03d}", anual)
        self.assertIn(str(sorteo.ganador_1), anual)
        pdf = self.client.get("/cuotas/sorteos/anual/?anio=2026&pdf=1")
        self.assertIn(pdf.status_code, (200, 503))

    def test_sin_premio_o_antes_del_corte_no_se_arma(self):
        from apps.cuotas.models import Sorteo

        self.client.post("/cuotas/sorteos/armar/", {"periodo": "2026-08", "premio_1": ""})
        Cuota.objects.create(
            inscripcion=self.jugadores[0].inscripciones.get(), periodo=date(2099, 1, 1),
            monto=Decimal("15000"), vencimiento=date(2099, 1, 10),
        )
        self.client.post("/cuotas/sorteos/armar/", {"periodo": "2099-01", "premio_1": "Pelota"})
        self.assertFalse(Sorteo.objects.exists())

    def test_chances_por_dia(self):
        from apps.cuotas.sorteo import chances_por_fecha

        agosto = self.agosto
        self.assertEqual(chances_por_fecha(date(2026, 7, 20), agosto), 10)  # adelantado
        self.assertEqual(chances_por_fecha(date(2026, 8, 1), agosto), 10)
        self.assertEqual(chances_por_fecha(date(2026, 8, 2), agosto), 9)
        self.assertEqual(chances_por_fecha(date(2026, 8, 10), agosto), 1)
        self.assertEqual(chances_por_fecha(date(2026, 8, 11), agosto), 0)
        self.assertEqual(chances_por_fecha(date(2026, 9, 1), agosto), 0)

    def test_el_11_no_entra_aunque_la_cuota_venza_despues(self):
        from apps.cuotas.sorteo import evaluar

        a = self.jugadores[3]
        c = Cuota.objects.get(inscripcion__alumno=a, periodo=self.agosto)
        c.vencimiento = date(2026, 8, 15)
        c.save()
        Pago.objects.create(cuota=c, monto=Decimal("15000"), fecha=date(2026, 8, 11))
        _, excluidos = evaluar(self.agosto)
        self.assertIn((a, "Pagó el 11/08, después del día 10"), excluidos)

    def test_reparto_proporcional(self):
        from collections import Counter

        from apps.cuotas.sorteo import repartir_numeros

        a = self.jugadores
        urna = repartir_numeros([
            {"jugador": a[0], "chances": 10}, {"jugador": a[1], "chances": 9},
            {"jugador": a[2], "chances": 1},
        ])
        self.assertEqual(len(urna), 1000)
        cuenta = Counter(urna)
        # 10/20, 9/20 y 1/20 de mil.
        self.assertEqual((cuenta[a[0]], cuenta[a[1]], cuenta[a[2]]), (500, 450, 50))

        # Con restos (3 iguales: 333,33…) los que sobran se reparten y suman 1000.
        urna = repartir_numeros([{"jugador": x, "chances": 1} for x in a[:3]])
        self.assertEqual(sorted(Counter(urna).values()), [333, 333, 334])

    def test_si_sale_alguien_que_ya_gano_pasa_al_siguiente(self):
        from apps.cuotas import sorteo as modulo

        a = self.jugadores
        duenios = {n: (a[0] if n < 990 else a[1]) for n in range(1000)}

        class BolilleroArreglado:
            def shuffle(self, lista):
                lista[:] = [5, 7, 995, 3]  # a0, a0 (ya ganó), a1, ...

        original = modulo._azar
        modulo._azar = BolilleroArreglado()
        try:
            ganadores, salieron = modulo.sortear(duenios, premios=2)
        finally:
            modulo._azar = original
        self.assertEqual(ganadores, [(a[0], 5), (a[1], 995)])
        self.assertEqual(salieron, [5, 7, 995], "El 7 salió pero era de quien ya había ganado")

    def test_la_pantalla_muestra_participantes(self):
        h = self.client.get("/cuotas/sorteos/?periodo=2026-08").content.decode()
        self.assertIn("Prueba0", h)
        self.assertIn("Debe un mes anterior", h)


@override_settings(ALLOWED_HOSTS=["*"])
class CertificadosPrivados(TestCase):
    def setUp(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from apps.medico.models import FichaMedica

        _, _, alumnos = crear_datos()
        self.jugador = alumnos[0]
        self.ficha = FichaMedica.objects.create(
            alumno=self.jugador, fecha_emision=date(2026, 3, 1), fecha_vencimiento=date(2027, 3, 1),
            archivo_original=SimpleUploadedFile("certificado.pdf", b"%PDF-1.4 certificado de prueba"),
        )
        self.addCleanup(self.ficha.archivo_original.delete, save=False)

    def test_no_se_guarda_en_media_ni_tiene_link(self):
        from pathlib import Path

        from django.conf import settings

        self.assertFalse((Path(settings.MEDIA_ROOT) / self.ficha.archivo_original.name).exists())
        with self.assertRaises(NotImplementedError):
            self.ficha.archivo_original.url

    def test_solo_la_subcomision_lo_ve(self):
        url = f"/medico/certificado/{self.ficha.pk}/"
        self.assertIn("/entrar/", self.client.get(url)["Location"])

        profe = get_user_model().objects.create_user("profe", "", "x", rol="profesor")
        self.client.force_login(profe)
        self.assertEqual(self.client.get(url).status_code, 302)

        self.client.force_login(get_user_model().objects.create_superuser("jefa", "", "x"))
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertEqual(r.content, b"%PDF-1.4 certificado de prueba")
        self.assertIn("no-store", r["Cache-Control"])

    def test_en_cloudinary_se_sube_privado(self):
        import os
        from unittest import mock

        from apps.core import almacenamiento

        import cloudinary

        self.addCleanup(cloudinary.reset_config)
        cloudinary.config(cloud_name="demo", api_key="k", api_secret="s")
        with mock.patch.dict(os.environ, {"CLOUDINARY_URL": "cloudinary://k:s@demo"}):
            almacenamiento._clase_cloudinary = None
            storage = almacenamiento._cloudinary_privado()()
            with mock.patch("cloudinary.uploader.upload", return_value={"public_id": "x"}) as subir:
                storage._upload("fichas_medicas/c.pdf", b"...")
            self.assertEqual(subir.call_args.kwargs["type"], "authenticated")
            url = storage._get_url("fichas_medicas/c")
            self.assertTrue(url.startswith("https://"), url)
            self.assertIn("/authenticated/s--", url, "Firmada y privada")
            with self.assertRaises(NotImplementedError):
                storage.url("fichas_medicas/c")


@override_settings(ALLOWED_HOSTS=["*"])
class LaCampanitaNoSePisa(TestCase):
    """Una pantalla que usa el nombre "pendientes" rompía el número de la campanita."""

    def test_campanita(self):
        crear_datos()
        Cuota.objects.create(
            inscripcion=Inscripcion.objects.first(), periodo=date(2026, 8, 1),
            monto=Decimal("1"), vencimiento=date(2026, 8, 10),
        )
        self.client.force_login(get_user_model().objects.create_superuser("jefa", "", "x"))
        for url in ("/cuotas/sorteos/", "/calendario/recordatorios/"):
            h = self.client.get(url).content.decode()
            self.assertNotIn("datetime.date", h, url)
            self.assertNotIn("Recordatorio object", h, url)
