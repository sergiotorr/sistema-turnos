from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connections
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from rest_framework.test import APIClient

from turnos.models import Zona, Turno
from turnos.services import generar_turno
from turnos.servicios import asignar_siguiente_turno, habilitar_funcionario_en_zona


class CicloAtencionTests(TestCase):
    def setUp(self):
        Usuario = get_user_model()

        self.zona = Zona.objects.create(
            codigo="ATE",
            nombre="Zona de atención",
            estado_operativo=True,
        )
        self.funcionario = Usuario.objects.create_user(
            username="funcionario_atencion",
            password="clave-temporal-pruebas",
        )
        self.otro_funcionario = Usuario.objects.create_user(
            username="otro_funcionario_atencion",
            password="clave-temporal-pruebas",
        )

        self.turno = generar_turno(
            zona_id=self.zona.id,
            nombre_ciudadano="CIUDADANO ATENCION",
        )

        habilitar_funcionario_en_zona(self.funcionario, self.zona)

        asignar_siguiente_turno(self.funcionario, self.zona.id)
        self.turno.refresh_from_db()

        self.url_iniciar = reverse(
            "api_iniciar_atencion",
            kwargs={"turno_id": self.turno.pk},
        )
        self.url_finalizar = reverse(
            "api_finalizar_atencion",
            kwargs={"turno_id": self.turno.pk},
        )
        self.cliente = APIClient()

    # --- Pruebas de Iniciar Atención ---

    def test_iniciar_requiere_autenticacion(self):
        respuesta = self.cliente.post(self.url_iniciar)
        self.assertEqual(respuesta.status_code, 401)
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, "ASIGNADO")
        self.assertIsNone(self.turno.fecha_inicio_atencion)

    def test_iniciar_otro_funcionario_no_puede(self):
        self.cliente.force_authenticate(user=self.otro_funcionario)
        respuesta = self.cliente.post(self.url_iniciar)
        self.assertEqual(respuesta.status_code, 400)
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, "ASIGNADO")
        self.assertIsNone(self.turno.fecha_inicio_atencion)

    def test_iniciar_solo_desde_estado_asignado(self):
        Turno.objects.filter(pk=self.turno.pk).update(estado="PENDIENTE")
        self.cliente.force_authenticate(user=self.funcionario)

        respuesta = self.cliente.post(self.url_iniciar)
        self.assertEqual(respuesta.status_code, 400)
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, "PENDIENTE")
        self.assertIsNone(self.turno.fecha_inicio_atencion)

    def test_iniciar_exitoso_cambia_estado_y_guarda_fecha(self):
        self.cliente.force_authenticate(user=self.funcionario)
        respuesta = self.cliente.post(self.url_iniciar)

        self.assertEqual(respuesta.status_code, 200)
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, "ATENDIENDO")
        self.assertIsNotNone(self.turno.fecha_inicio_atencion)

    # --- Pruebas de Finalizar Atención ---

    def test_finalizar_requiere_autenticacion(self):
        Turno.objects.filter(pk=self.turno.pk).update(estado="ATENDIENDO")
        respuesta = self.cliente.post(self.url_finalizar)

        self.assertEqual(respuesta.status_code, 401)
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, "ATENDIENDO")
        self.assertIsNone(self.turno.fecha_fin_atencion)

    def test_finalizar_otro_funcionario_no_puede(self):
        Turno.objects.filter(pk=self.turno.pk).update(estado="ATENDIENDO")
        self.cliente.force_authenticate(user=self.otro_funcionario)

        respuesta = self.cliente.post(self.url_finalizar)
        self.assertEqual(respuesta.status_code, 400)
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, "ATENDIENDO")
        self.assertIsNone(self.turno.fecha_fin_atencion)

    def test_finalizar_rechaza_turno_en_asignado_sin_iniciar(self):
        self.cliente.force_authenticate(user=self.funcionario)
        respuesta = self.cliente.post(self.url_finalizar)

        self.assertEqual(respuesta.status_code, 400)
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, "ASIGNADO")
        self.assertIsNone(self.turno.fecha_fin_atencion)

    def test_finalizar_exitoso_desde_atendiendo(self):
        self.cliente.force_authenticate(user=self.funcionario)
        self.cliente.post(self.url_iniciar)

        respuesta = self.cliente.post(self.url_finalizar)
        self.assertEqual(respuesta.status_code, 200)
        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, "ESPERANDO_ENCUESTA")
        self.assertIsNotNone(self.turno.fecha_inicio_atencion)
        self.assertIsNotNone(self.turno.fecha_fin_atencion)


class FinalizarConcurrenteTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        Usuario = get_user_model()
        self.zona = Zona.objects.create(
            codigo="FNC",
            nombre="Zona concurrencia finalizar",
            estado_operativo=True,
        )
        self.funcionario = Usuario.objects.create_user(
            username="func_concurrente_fin",
            password="clave-temporal-pruebas",
        )
        self.turno = generar_turno(
            zona_id=self.zona.id,
            nombre_ciudadano="CIUDADANO CONCURRENTE",
        )
        Turno.objects.filter(pk=self.turno.pk).update(
            estado="ATENDIENDO",
            funcionario_asignado=self.funcionario,
        )
        self.url_finalizar = reverse(
            "api_finalizar_atencion",
            kwargs={"turno_id": self.turno.pk},
        )

    def _enviar_finalizacion(self, barrera):
        close_old_connections()
        try:
            cliente = APIClient()
            cliente.force_authenticate(user=self.funcionario)
            barrera.wait(timeout=15)
            respuesta = cliente.post(self.url_finalizar)
            return respuesta.status_code
        finally:
            connections.close_all()

    def test_finalizacion_simultanea_solo_procede_una_vez(self):
        cantidad = 10
        barrera = Barrier(cantidad)

        with ThreadPoolExecutor(max_workers=cantidad) as executor:
            futuros = [
                executor.submit(self._enviar_finalizacion, barrera)
                for _ in range(cantidad)
            ]
            estados = [f.result() for f in futuros]

        self.assertEqual(estados.count(200), 1, f"Estados obtenidos: {estados}")
        self.assertEqual(estados.count(400), cantidad - 1, f"Estados obtenidos: {estados}")

        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, "ESPERANDO_ENCUESTA")
        self.assertIsNotNone(self.turno.fecha_fin_atencion)
