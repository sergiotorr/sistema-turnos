from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from turnos.models import Zona, Turno, Encuesta
from turnos.services import generar_turno
from turnos.servicios import asignar_siguiente_turno, habilitar_funcionario_en_zona


class OmitirEncuestaTests(TestCase):
    def setUp(self):
        Usuario = get_user_model()

        self.zona = Zona.objects.create(
            codigo="OMI",
            nombre="Zona de omisión",
            estado_operativo=True,
        )

        self.funcionario = Usuario.objects.create_user(
            username="funcionario_omitir",
            password="clave-temporal-pruebas",
        )
        self.otro_funcionario = Usuario.objects.create_user(
            username="otro_funcionario",
            password="clave-temporal-pruebas",
        )

        habilitar_funcionario_en_zona(self.funcionario, self.zona)
        habilitar_funcionario_en_zona(self.otro_funcionario, self.zona)


        self.turno = generar_turno(
            zona_id=self.zona.id,
            nombre_ciudadano="CIUDADANO UNO",
        )
        self.turno_siguiente = generar_turno(
            zona_id=self.zona.id,
            nombre_ciudadano="CIUDADANO DOS",
        )

        Turno.objects.filter(pk=self.turno.pk).update(
            estado="ESPERANDO_ENCUESTA",
            funcionario_asignado=self.funcionario,
        )

        self.url = reverse(
            "api_omitir_encuesta",
            kwargs={"turno_id": self.turno.pk},
        )
        self.cliente = APIClient()

    def test_requiere_autenticacion(self):
        respuesta = self.cliente.post(self.url)

        self.assertEqual(respuesta.status_code, 401)
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, "ESPERANDO_ENCUESTA")

    def test_otro_funcionario_no_puede_omitir(self):
        self.cliente.force_authenticate(user=self.otro_funcionario)

        respuesta = self.cliente.post(self.url)

        self.assertEqual(respuesta.status_code, 400)
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, "ESPERANDO_ENCUESTA")

    def test_solo_se_omite_si_espera_encuesta(self):
        Turno.objects.filter(pk=self.turno.pk).update(estado="ASIGNADO")
        self.cliente.force_authenticate(user=self.funcionario)

        respuesta = self.cliente.post(self.url)

        self.assertEqual(respuesta.status_code, 400)
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, "ASIGNADO")

    def test_omite_y_cierra_sin_encuesta(self):
        self.cliente.force_authenticate(user=self.funcionario)

        respuesta = self.cliente.post(self.url)

        self.assertEqual(respuesta.status_code, 200)
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, "CERRADO")
        self.assertFalse(
            Encuesta.objects.filter(turno=self.turno).exists()
        )

    def test_funcionario_queda_libre_despues_de_omitir(self):
        siguiente_pendiente = (
            Turno.objects
            .filter(zona=self.zona, estado="PENDIENTE")
            .order_by("fecha_creacion", "pk")
            .first()
        )

        self.cliente.force_authenticate(user=self.funcionario)
        respuesta = self.cliente.post(self.url)
        self.assertEqual(respuesta.status_code, 200)

        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, "CERRADO")

        despues = asignar_siguiente_turno(
            self.funcionario,
            self.zona.id,
        )
        self.assertEqual(despues.get("folio"), siguiente_pendiente.folio)

    def test_no_se_puede_responder_encuesta_tras_omitir(self):
        self.cliente.force_authenticate(user=self.funcionario)
        self.cliente.post(self.url)

        ciudadano = APIClient()
        respuesta = ciudadano.post(
            reverse(
                "api_registrar_encuesta",
                kwargs={"turno_id": self.turno.pk},
            ),
            {"respuestas_json": {"pregunta_1": 5}},
            format="json",
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertFalse(
            Encuesta.objects.filter(turno=self.turno).exists()
        ) 