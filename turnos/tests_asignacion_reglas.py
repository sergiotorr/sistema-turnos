from django.contrib.auth import get_user_model
from django.test import TestCase

from turnos.models import Zona, Turno
from turnos.services import generar_turno
from turnos.servicios import asignar_siguiente_turno, habilitar_funcionario_en_zona


class ReglasAsignacionTests(TestCase):
    """
    Reglas de negocio de la asignación: cuándo un funcionario
    puede o no recibir un turno nuevo.
    """

    def setUp(self):
        Usuario = get_user_model()

        self.zona = Zona.objects.create(
            codigo="REG",
            nombre="Zona de reglas",
            estado_operativo=True,
        )

        self.funcionario = Usuario.objects.create_user(
            username="funcionario_reglas",
            password="clave-temporal-pruebas",
        )

        habilitar_funcionario_en_zona(self.funcionario, self.zona)

        self.turno_1 = generar_turno(
            zona_id=self.zona.id,
            nombre_ciudadano="CIUDADANO UNO",
        )
        self.turno_2 = generar_turno(
            zona_id=self.zona.id,
            nombre_ciudadano="CIUDADANO DOS",
        )

    def test_libera_ventanilla_al_pasar_a_esperando_encuesta(self):
        primero = asignar_siguiente_turno(
            self.funcionario,
            self.zona.id,
        )
        self.assertEqual(primero.get("folio"), self.turno_1.folio)

        self.turno_1.refresh_from_db()
        self.turno_1.estado = "ESPERANDO_ENCUESTA"
        self.turno_1.save(update_fields=["estado"])

        segundo = asignar_siguiente_turno(
            self.funcionario,
            self.zona.id,
        )
        self.assertEqual(
            segundo.get("folio"),
            self.turno_2.folio,
            f"La ventanilla debía quedar libre al pasar a ESPERANDO_ENCUESTA. Resultado: {segundo}",
        )

    def test_recibe_turno_cuando_el_anterior_ya_esta_cerrado(self):
        asignar_siguiente_turno(self.funcionario, self.zona.id)

        Turno.objects.filter(pk=self.turno_1.pk).update(
            estado="CERRADO",
        )

        segundo = asignar_siguiente_turno(
            self.funcionario, self.zona.id
        )

        self.assertEqual(segundo.get("folio"), self.turno_2.folio)