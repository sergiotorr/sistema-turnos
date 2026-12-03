import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import close_old_connections, connections
from django.test import TransactionTestCase
from django.urls import reverse
from rest_framework.test import APIClient

from turnos.models import Zona, Turno, Encuesta
from turnos.services import generar_turno


class EncuestaConcurrenteTests(TransactionTestCase):
    """
    Comprueba que varias solicitudes simultáneas de encuesta
    para el mismo turno registren una sola encuesta y que
    ninguna termine en error interno (HTTP 500).
    """

    reset_sequences = True

    def setUp(self):
        self.zona = Zona.objects.create(
            codigo="ENC",
            nombre="Zona de encuestas",
            estado_operativo=True,
        )

        self.turno = generar_turno(
            zona_id=self.zona.id,
            nombre_ciudadano="CIUDADANO DE PRUEBA",
        )

        # Dejamos el turno listo para recibir la encuesta.
        Turno.objects.filter(pk=self.turno.pk).update(
            estado="ESPERANDO_ENCUESTA",
        )

        self.url = reverse(
            "api_registrar_encuesta",
            kwargs={"turno_id": self.turno.pk},
        )

    def enviar_encuesta(self, barrera):
        close_old_connections()

        try:
            cliente = APIClient()

            # Sincronizamos el inicio de todas las solicitudes.
            barrera.wait(timeout=15)

            try:
                respuesta = cliente.post(
                    self.url,
                    {"respuestas_json": {"pregunta_1": 5}},
                    format="json",
                )
            except Exception as error:
                return {"status": None, "excepcion": repr(error)}

            return {"status": respuesta.status_code, "excepcion": None}

        finally:
            connections.close_all()

    def test_encuestas_simultaneas_del_mismo_turno(self):
        cantidad = int(os.environ.get("CONCURRENCIA_SOLICITUDES", "10"))
        barrera = Barrier(cantidad)

        with ThreadPoolExecutor(max_workers=cantidad) as executor:
            futuros = [
                executor.submit(self.enviar_encuesta, barrera)
                for _ in range(cantidad)
            ]
            resultados = [futuro.result() for futuro in futuros]

        excepciones = [
            r["excepcion"] for r in resultados if r["excepcion"]
        ]
        estados = [r["status"] for r in resultados]

        self.assertEqual(
            excepciones,
            [],
            msg=f"Hubo errores internos no controlados: {excepciones}",
        )

        self.assertEqual(
            estados.count(201),
            1,
            msg=f"Se esperaba un solo 201. Estados: {estados}",
        )

        self.assertEqual(
            estados.count(400),
            cantidad - 1,
            msg=f"Las demás debían responder 400. Estados: {estados}",
        )

        self.assertEqual(
            Encuesta.objects.filter(turno=self.turno).count(),
            1,
        )

        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, "CERRADO")