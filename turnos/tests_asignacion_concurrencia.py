from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import TransactionTestCase

from turnos.models import Zona, Turno
from turnos.services import generar_turno
from turnos.servicios import asignar_siguiente_turno, habilitar_funcionario_en_zona


class AsignacionConcurrenteTests(TransactionTestCase):
    """
    Comprueba que varios funcionarios puedan tomar turnos
    simultáneamente sin recibir el mismo turno.

    También verifica que un mismo funcionario no pueda
    recibir dos turnos activos mediante solicitudes simultáneas.
    """

    reset_sequences = True

    def setUp(self):
        Usuario = get_user_model()

        # Creamos una zona exclusiva para las pruebas.
        self.zona = Zona.objects.create(
            codigo="ASIG",
            nombre="Zona de asignación",
            estado_operativo=True,
        )

        # Creamos 20 funcionarios de prueba.
        self.funcionarios = [
            Usuario.objects.create_user(
                username=f"funcionario_prueba_{i}",
                password="clave-temporal-pruebas",
            )
            for i in range(20)
        ]

        for funcionario in self.funcionarios:
            habilitar_funcionario_en_zona(funcionario, self.zona)


        # Creamos 20 turnos pendientes.
        self.turnos_iniciales = [
            generar_turno(
                zona_id=self.zona.id,
                nombre_ciudadano=f"CIUDADANO DE PRUEBA {i}",
            )
            for i in range(20)
        ]

    def asignar_turno_concurrentemente(self, funcionario_id, barrera):
        """
        Cada hilo obtiene su propia conexión y recupera
        al funcionario desde la base de datos.
        """
        from django.db import close_old_connections

        close_old_connections()

        try:
            Usuario = get_user_model()

            funcionario = Usuario.objects.get(
                pk=funcionario_id
            )

            # Sincronizamos el inicio de las solicitudes.
            barrera.wait(timeout=15)

            resultado = asignar_siguiente_turno(
                funcionario=funcionario,
                zona_id=self.zona.id,
            )

            return resultado

        finally:
            connections.close_all()

    def test_no_se_asigna_el_mismo_turno_a_dos_funcionarios(self):
        """
        Comprueba que 20 funcionarios puedan recibir
        20 turnos distintos de forma concurrente.
        """
        cantidad = len(self.funcionarios)
        barrera = Barrier(cantidad)

        with ThreadPoolExecutor(max_workers=cantidad) as executor:
            futuros = [
                executor.submit(
                    self.asignar_turno_concurrentemente,
                    funcionario.pk,
                    barrera,
                )
                for funcionario in self.funcionarios
            ]

            resultados = [
                futuro.result()
                for futuro in futuros
            ]

        # Todos los funcionarios deben haber recibido un turno.
        exitosos = [
            resultado
            for resultado in resultados
            if resultado.get("folio")
        ]

        self.assertEqual(
            len(exitosos),
            cantidad,
            msg=(
                "No todas las asignaciones tuvieron éxito: "
                f"{resultados}"
            ),
        )

        # Cada turno asignado debe tener un folio diferente.
        folios = [
            resultado["folio"]
            for resultado in exitosos
        ]

        self.assertEqual(
            len(folios),
            len(set(folios)),
            msg=(
                "Se asignó un mismo folio más de una vez: "
                f"{folios}"
            ),
        )

        # Comprobamos el estado de los turnos en la base de datos.
        turnos_asignados = Turno.objects.filter(
            zona=self.zona,
            estado="ASIGNADO",
        )

        self.assertEqual(
            turnos_asignados.count(),
            cantidad,
        )

        # Cada funcionario debe tener exactamente un turno asignado.
        funcionarios_con_turno = list(
            turnos_asignados.values_list(
                "funcionario_asignado_id",
                flat=True,
            )
        )

        self.assertEqual(
            len(funcionarios_con_turno),
            cantidad,
        )

        self.assertEqual(
            len(set(funcionarios_con_turno)),
            cantidad,
            msg="Algún funcionario recibió más de un turno.",
        )

    def test_un_funcionario_no_puede_recibir_dos_turnos_simultaneos(self):
        """
        Comprueba que dos solicitudes simultáneas del mismo
        funcionario no generen dos asignaciones activas.
        """
        funcionario = self.funcionarios[0]
        barrera = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futuros = [
                executor.submit(
                    self.asignar_turno_concurrentemente,
                    funcionario.pk,
                    barrera,
                )
                for _ in range(2)
            ]

            resultados = [
                futuro.result()
                for futuro in futuros
            ]

        # Solo una solicitud debe conseguir asignar un turno.
        exitosos = [
            resultado
            for resultado in resultados
            if resultado.get("folio")
        ]

        self.assertEqual(
            len(exitosos),
            1,
            msg=(
                "Se esperaba una sola asignación exitosa. "
                f"Resultados: {resultados}"
            ),
        )

        # La otra solicitud debe informar que ya existe
        # un turno activo para el funcionario.
        rechazados = [
            resultado
            for resultado in resultados
            if resultado.get("error")
        ]

        self.assertEqual(
            len(rechazados),
            1,
            msg=(
                "La segunda solicitud debería haberse rechazado. "
                f"Resultados: {resultados}"
            ),
        )

        # Verificamos directamente la base de datos.
        turnos_activos = Turno.objects.filter(
            funcionario_asignado=funcionario,
            estado__in=["ASIGNADO", "ATENDIENDO"],
        ).count()

        self.assertEqual(
            turnos_activos,
            1,
            msg=(
                "El funcionario debe terminar con exactamente "
                f"un turno activo, pero tiene {turnos_activos}."
            ),
        )