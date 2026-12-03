import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import connections
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from turnos.models import Zona, Tramite, Turno, ContadorTurno


class ConcurrenciaGenerarTurnoTests(TransactionTestCase):
    """
    Prueba la generación concurrente de turnos utilizando PostgreSQL
    y conexiones independientes por hilo.
    """

    reset_sequences = True

    def obtener_cantidad_solicitudes(self):
        """
        Obtiene la cantidad de solicitudes concurrentes desde
        una variable de entorno. El valor predeterminado es 50.
        """
        return int(os.environ.get("CONCURRENCIA_SOLICITUDES", "50"))

    def setUp(self):
        self.zona = Zona.objects.create(
            codigo="CONC",
            nombre="Zona de concurrencia",
            estado_operativo=True,
        )

        self.tramite = Tramite.objects.create(
            nombre="Trámite de concurrencia",
            estado_disponibilidad=True,
        )

        # La relación se establece desde Tramite.
        self.tramite.zonas.add(self.zona)

    def realizar_peticion(self, indice, barrera):
        """
        Cada hilo utiliza su propio cliente y su propia conexión
        de base de datos.
        """
        from django.db import close_old_connections

        close_old_connections()

        try:
            payload = {
                "zona": self.zona.id,
                "tramite": self.tramite.id,
                "rfc_ciudadano": f"XAXX010101{indice:03d}",
                "nombre_ciudadano": f"CIUDADANO DE PRUEBA {indice}",
                "confirmacion_requisitos": True,
            }

            # Esperamos a que todos los hilos estén preparados.
            barrera.wait(timeout=15)

            cliente = APIClient()

            respuesta = cliente.post(
                "/api/turnos/generar/",
                payload,
                format="json",
            )

            return {
                "status_code": respuesta.status_code,
                "data": respuesta.data,
            }

        finally:
            # Cierra las conexiones pertenecientes al hilo actual.
            connections.close_all()

    def ejecutar_solicitudes_concurrentes(self, cantidad):
        """
        Ejecuta varias peticiones concurrentes y devuelve
        sus resultados.
        """
        barrera = Barrier(cantidad)

        with ThreadPoolExecutor(max_workers=cantidad) as executor:
            futuros = [
                executor.submit(
                    self.realizar_peticion,
                    indice,
                    barrera,
                )
                for indice in range(cantidad)
            ]

            # Si un hilo genera una excepción, result() la hace visible.
            return [futuro.result() for futuro in futuros]

    def comprobar_resultados(self, resultados, cantidad):
        """
        Comprueba las respuestas HTTP, la cantidad de turnos,
        la unicidad de los folios y la secuencia de consecutivos.
        """
        codigos = [
            resultado["status_code"]
            for resultado in resultados
        ]

        self.assertEqual(
            codigos,
            [201] * cantidad,
            msg=(
                "Se esperaban respuestas HTTP 201. "
                f"Resultados: {resultados}"
            ),
        )

        turnos = list(
            Turno.objects.filter(zona=self.zona).order_by("folio")
        )

        self.assertEqual(
            len(turnos),
            cantidad,
            msg=(
                "La cantidad de turnos creados no coincide "
                "con las solicitudes."
            ),
        )

        folios = [turno.folio for turno in turnos]

        self.assertEqual(
            len(folios),
            len(set(folios)),
            msg=f"Se encontraron folios duplicados: {folios}",
        )

        consecutivos = sorted(
            int(folio.rsplit("-", 1)[1])
            for folio in folios
        )

        self.assertEqual(
            consecutivos,
            list(range(1, cantidad + 1)),
            msg=f"Los consecutivos no son continuos: {consecutivos}",
        )

        contador = ContadorTurno.objects.get(
            zona=self.zona,
            fecha=timezone.localdate(),
        )

        self.assertEqual(
            contador.ultimo_numero,
            cantidad,
            msg=(
                "El contador no coincide con la cantidad "
                "de turnos creados."
            ),
        )

    def test_concurrencia_sin_contador_previo(self):
        """
        Prueba el caso delicado: todas las solicitudes llegan
        cuando todavía no existe un contador para la zona y fecha.
        """
        cantidad = self.obtener_cantidad_solicitudes()

        self.assertFalse(
            ContadorTurno.objects.filter(
                zona=self.zona,
                fecha=timezone.localdate(),
            ).exists()
        )

        resultados = self.ejecutar_solicitudes_concurrentes(cantidad)

        self.comprobar_resultados(resultados, cantidad)

    def test_concurrencia_con_contador_existente(self):
        """
        Prueba las solicitudes concurrentes cuando el contador
        ya existe.
        """
        cantidad = self.obtener_cantidad_solicitudes()

        ContadorTurno.objects.create(
            zona=self.zona,
            fecha=timezone.localdate(),
            ultimo_numero=0,
        )

        resultados = self.ejecutar_solicitudes_concurrentes(cantidad)

        self.comprobar_resultados(resultados, cantidad)