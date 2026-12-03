
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from turnos.models import Requisito, Tramite, Zona
from turnos.services import generar_turno
from turnos.servicios import asignar_siguiente_turno, habilitar_funcionario_en_zona


class PanelFuncionarioTests(TestCase):
    def setUp(self):
        Usuario = get_user_model()

        self.zona = Zona.objects.create(
            codigo="PAN",
            nombre="Zona Panel",
            estado_operativo=True,
        )
        self.tramite = Tramite.objects.create(
            nombre="Constancia",
            estado_disponibilidad=True,
        )
        self.tramite.zonas.add(self.zona)

        Requisito.objects.create(
            tramite=self.tramite,
            descripcion="Identificación oficial vigente",
            obligatorio=True,
        )

        self.funcionario = Usuario.objects.create_user(
            username="func_panel",
            first_name="Ana",
            last_name="López",
            password="clave-temporal-pruebas",
        )
        habilitar_funcionario_en_zona(self.funcionario, self.zona)

        self.usuario_comun = Usuario.objects.create_user(
            username="comun_panel",
            password="clave-temporal-pruebas",
        )

        self.turno = generar_turno(
            zona_id=self.zona.id,
            tramite_id=self.tramite.id,
            rfc_ciudadano="XAXX010101000",
            nombre_ciudadano="CIUDADANO PANEL",
        )

        self.url_panel = reverse("api_mi_panel_funcionario")
        self.url_estado = reverse("api_cambiar_estado_funcionario")
        self.cliente = APIClient()

    def test_panel_requiere_autenticacion_y_rol(self):
        resp_anon = self.cliente.get(self.url_panel)
        self.assertEqual(resp_anon.status_code, 401)

        self.cliente.force_authenticate(user=self.usuario_comun)
        resp_comun = self.cliente.get(self.url_panel)
        self.assertEqual(resp_comun.status_code, 403)

    def test_pausado_y_fuera_de_servicio_impiden_recibir_turnos(self):
        self.cliente.force_authenticate(user=self.funcionario)

        for estado in ("PAUSADO", "FUERA_DE_SERVICIO"):
            resp = self.cliente.post(
                self.url_estado,
                {"estado_operativo": estado},
                format="json",
            )
            self.assertEqual(resp.status_code, 200)

            asignacion = asignar_siguiente_turno(
                self.funcionario, self.zona.id
            )
            self.assertEqual(asignacion.get("status_code"), 409)

        # Al regresar a DISPONIBLE, el turno pendiente debe asignarse automáticamente.
        resp_disp = self.cliente.post(
            self.url_estado,
            {"estado_operativo": "DISPONIBLE"},
            format="json",
        )
        self.assertEqual(resp_disp.status_code, 200)

        self.turno.refresh_from_db()
        self.assertEqual(self.turno.estado, "ASIGNADO")

    def test_no_puede_pausar_con_turno_activo_y_panel_lo_recupera(self):
        asignar_siguiente_turno(self.funcionario, self.zona.id)
        self.cliente.force_authenticate(user=self.funcionario)

        # Intentar pausar mientras tiene turno asignado devuelve 409.
        resp_pausa = self.cliente.post(
            self.url_estado,
            {"estado_operativo": "PAUSADO"},
            format="json",
        )
        self.assertEqual(resp_pausa.status_code, 409)

        # Consultar el panel devuelve estado ATENDIENDO, el turno activo y sus requisitos.
        resp_panel = self.cliente.get(self.url_panel)
        self.assertEqual(resp_panel.status_code, 200)
        self.assertEqual(resp_panel.data["estado_operativo"], "ATENDIENDO")
        self.assertEqual(
            resp_panel.data["turno_activo"]["folio"], self.turno.folio
        )
        self.assertEqual(
            len(resp_panel.data["turno_activo"]["requisitos_declarados"]), 1
        )
