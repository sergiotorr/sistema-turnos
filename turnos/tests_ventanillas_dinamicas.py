from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from turnos.models import Tramite, Turno, Ventanilla, Zona
from turnos.servicios import habilitar_funcionario_en_zona


class VentanillasDinamicasYMonitorTests(TestCase):
    def setUp(self):
        Usuario = get_user_model()

        self.zona = Zona.objects.create(
            codigo="PRE",
            nombre="Preescolar",
            estado_operativo=True,
        )
        self.tramite = Tramite.objects.create(
            nombre="Inscripción Preescolar",
            estado_disponibilidad=True,
        )
        self.tramite.zonas.add(self.zona)

        # Creamos 3 ventanillas en la zona Preescolar
        self.v1 = Ventanilla.objects.create(zona=self.zona, nombre="Ventanilla 1", activa=True)
        self.v2 = Ventanilla.objects.create(zona=self.zona, nombre="Ventanilla 2", activa=True)
        self.v3 = Ventanilla.objects.create(zona=self.zona, nombre="Ventanilla 3", activa=True)

        # Creamos 3 funcionarios, uno en cada ventanilla
        self.funcionarios = []
        for idx, ventanilla in enumerate((self.v1, self.v2, self.v3), start=1):
            user = Usuario.objects.create_user(
                username=f"func_pre_{idx}",
                password="clave-segura-pruebas",
            )
            habilitar_funcionario_en_zona(user, self.zona)
            # Aseguramos el vínculo exacto con la ventanilla
            Ventanilla.objects.filter(funcionario_actual=user).update(funcionario_actual=None)
            ventanilla.funcionario_actual = user
            ventanilla.save(update_fields=["funcionario_actual"])
            self.funcionarios.append(user)

        self.cliente = APIClient()

    def _crear_turno_api(self, sufijo):
        return self.cliente.post(
            reverse("api_generar_turno"),
            {
                "zona": self.zona.id,
                "tramite": self.tramite.id,
                "rfc_ciudadano": f"XAXX01010100{sufijo}",
                "nombre_ciudadano": f"CIUDADANO {sufijo}",
                "confirmacion_requisitos": True,
            },
            format="json",
        )

    def test_distribucion_dinamica_y_cola_cuando_todas_ocupadas(self):
        # 1. Llegan 3 ciudadanos: se asignan automáticamente a Ventanilla 1, 2 y 3
        r1 = self._crear_turno_api(1)
        r2 = self._crear_turno_api(2)
        r3 = self._crear_turno_api(3)

        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r2.status_code, 201)
        self.assertEqual(r3.status_code, 201)

        ventanillas_asignadas = {
            r1.data["ventanilla_nombre"],
            r2.data["ventanilla_nombre"],
            r3.data["ventanilla_nombre"],
        }
        self.assertEqual(
            ventanillas_asignadas,
            {"Ventanilla 1", "Ventanilla 2", "Ventanilla 3"},
        )

        # 2. Llega un 4to ciudadano con las 3 ventanillas ocupadas: debe quedar PENDIENTE sin ventanilla
        r4 = self._crear_turno_api(4)
        self.assertEqual(r4.status_code, 201)
        self.assertEqual(r4.data["estado"], "PENDIENTE")
        self.assertIsNone(r4.data["ventanilla_nombre"])

        # Verificamos en la pantalla pública que el 4to turno NO muestre ventanilla
        resp_pantalla = self.cliente.get(reverse("api_pantalla_turnos"))
        self.assertEqual(resp_pantalla.status_code, 200)
        self.assertEqual(len(resp_pantalla.data["en_atencion"]), 3)
        self.assertEqual(len(resp_pantalla.data["proximos_turnos"]), 1)
        self.assertEqual(len(resp_pantalla.data["en_espera"]), 1)
        self.assertIsNone(resp_pantalla.data["en_espera"][0]["ventanilla_nombre"])
        self.assertIsNone(resp_pantalla.data["proximos_turnos"][0]["ventanilla_nombre"])

        # 3. Ventanilla 1 inicia y finaliza su atención -> libera Ventanilla 1 y toma automáticamente al 4to ciudadano
        turno_1 = Turno.objects.get(pk=r1.data["id"])
        func_1 = turno_1.funcionario_asignado
        ventanilla_1_nombre = turno_1.ventanilla.nombre

        cliente_func = APIClient()
        cliente_func.force_authenticate(user=func_1)
        cliente_func.post(reverse("api_iniciar_atencion", kwargs={"turno_id": turno_1.id}))
        resp_fin = cliente_func.post(
            reverse("api_finalizar_atencion", kwargs={"turno_id": turno_1.id})
        )
        self.assertEqual(resp_fin.status_code, 200)

        turno_4 = Turno.objects.get(pk=r4.data["id"])
        self.assertEqual(turno_4.estado, "ASIGNADO")
        self.assertEqual(turno_4.ventanilla.nombre, ventanilla_1_nombre)
        self.assertEqual(turno_4.funcionario_asignado, func_1)
