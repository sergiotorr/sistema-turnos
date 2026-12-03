
from datetime import date

from django.test import TestCase
from django.utils import timezone

from turnos.models import Zona, Tramite, Turno, ContadorTurno
from turnos.services import generar_turno


class GenerarTurnoTests(TestCase):
    def setUp(self):
        self.zona = Zona.objects.create(
            codigo="TEST",
            nombre="Zona de pruebas",
            estado_operativo=True,
        )

        self.tramite = Tramite.objects.create(
            nombre="Trámite de prueba",
            estado_disponibilidad=True,
        )
        self.tramite.zonas.add(self.zona)

    def test_generar_turno_con_folio_correcto(self):
        turno = generar_turno(
            zona_id=self.zona.id,
            tramite_id=self.tramite.id,
            rfc_ciudadano="XAXX010101000",
            nombre_ciudadano="CIUDADANO DE PRUEBA",
        )

        fecha_folio = timezone.localdate().strftime("%y%m%d")

        self.assertEqual(
            turno.folio,
            f"TEST-{fecha_folio}-0001",
        )
        self.assertEqual(turno.estado, "PENDIENTE")
        self.assertEqual(turno.zona, self.zona)
        self.assertEqual(turno.tramite, self.tramite)

    def test_consecutivo_incrementa_en_la_misma_zona(self):
        primero = generar_turno(
            zona_id=self.zona.id,
            tramite_id=self.tramite.id,
        )
        segundo = generar_turno(
            zona_id=self.zona.id,
            tramite_id=self.tramite.id,
        )

        fecha_folio = timezone.localdate().strftime("%y%m%d")

        self.assertEqual(primero.folio, f"TEST-{fecha_folio}-0001")
        self.assertEqual(segundo.folio, f"TEST-{fecha_folio}-0002")

    def test_no_permite_una_zona_inexistente(self):
        with self.assertRaisesMessage(
            ValueError,
            "La zona solicitada no existe.",
        ):
            generar_turno(zona_id=999999)

        self.assertEqual(Turno.objects.count(), 0)
        self.assertEqual(ContadorTurno.objects.count(), 0)

    def test_no_permite_una_zona_inactiva(self):
        self.zona.estado_operativo = False
        self.zona.save(update_fields=["estado_operativo"])

        with self.assertRaisesMessage(
            ValueError,
            "La zona seleccionada no está operativa.",
        ):
            generar_turno(zona_id=self.zona.id)

        self.assertEqual(Turno.objects.count(), 0)
        self.assertEqual(ContadorTurno.objects.count(), 0)

    def test_no_permite_un_tramite_de_otra_zona(self):
        otra_zona = Zona.objects.create(
            codigo="OTRA",
            nombre="Otra zona",
            estado_operativo=True,
        )

        otro_tramite = Tramite.objects.create(
            nombre="Trámite de otra zona",
            estado_disponibilidad=True,
        )
        otro_tramite.zonas.add(otra_zona)

        with self.assertRaisesMessage(
            ValueError,
            "El trámite seleccionado no está disponible en esta zona.",
        ):
            generar_turno(
                zona_id=self.zona.id,
                tramite_id=otro_tramite.id,
            )

        self.assertEqual(Turno.objects.count(), 0)
        self.assertEqual(ContadorTurno.objects.count(), 0)
