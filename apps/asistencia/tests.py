"""Asistencia: quién la toma, qué se guarda y el historial."""

from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.asistencia.models import Asistencia
from apps.core.models import Categoria
from apps.core.tests import crear_datos


@override_settings(ALLOWED_HOSTS=["*"])
class TomarAsistencia(TestCase):
    def setUp(self):
        self.temporada, self.categoria, self.jugadores = crear_datos()
        U = get_user_model()
        self.profe = U.objects.create_user("profe", "", "x", rol="profesor")
        self.otro_profe = U.objects.create_user("otro", "", "x", rol="profesor")
        self.categoria.profesor = self.profe
        self.categoria.save()
        self.hoy = timezone.localdate()
        self.url = f"/asistencia/{self.categoria.pk}/"
        self.ins = [j.inscripciones.get() for j in self.jugadores]

    def _post(self, fecha=None, **estados):
        datos = {f"estado_{i.pk}": estados.get(f"e{n}", "presente") for n, i in enumerate(self.ins)}
        datos[f"nota_{self.ins[1].pk}"] = estados.get("nota", "")
        q = f"?fecha={fecha:%Y-%m-%d}" if fecha else ""
        return self.client.post(self.url + q, datos)

    def test_el_profe_de_la_categoria_toma_y_corrige(self):
        self.client.force_login(self.profe)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self._post(e1="ausente", nota="Lesionada")
        self.assertEqual(Asistencia.objects.filter(fecha=self.hoy).count(), 2)
        self.assertEqual(Asistencia.objects.get(inscripcion=self.ins[1]).nota, "Lesionada")
        self._post(e1="presente")  # corrige: no duplica
        self.assertEqual(Asistencia.objects.filter(fecha=self.hoy).count(), 2)
        self.assertEqual(Asistencia.objects.get(inscripcion=self.ins[1]).estado, "presente")

    def test_otro_profe_no_ve_ni_toca(self):
        self.client.force_login(self.otro_profe)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self._post()
        self.assertFalse(Asistencia.objects.exists())

    def test_tesoreria_mira_pero_no_toca(self):
        self.client.force_login(get_user_model().objects.create_user("teso", "", "x", rol="tesoreria"))
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self._post()
        self.assertFalse(Asistencia.objects.exists())

    def test_no_se_toma_un_dia_futuro_ni_un_estado_inventado(self):
        self.client.force_login(self.profe)
        self._post(fecha=self.hoy + timedelta(days=1))
        self.assertFalse(Asistencia.objects.exists())
        self._post(e0="justificado")
        self.assertEqual(list(Asistencia.objects.values_list("inscripcion", flat=True)), [self.ins[1].pk])

    def test_historial(self):
        self.client.force_login(self.profe)
        self._post(e1="ausente")
        r = self.client.get(f"/asistencia/{self.categoria.pk}/historial/")
        self.assertEqual(r.status_code, 200)
