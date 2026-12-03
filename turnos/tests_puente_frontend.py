from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from turnos.models import Zona
from turnos.services import generar_turno
from turnos.servicios import habilitar_funcionario_en_zona


class PuenteFrontendTests(TestCase):
    def setUp(self):
        Usuario = get_user_model()

        self.zona = Zona.objects.create(
            codigo="WEB",
            nombre="Zona Web",
            estado_operativo=True,
        )
        self.funcionario = Usuario.objects.create_user(
            username="func_web",
            password="clave-segura-pruebas",
        )
        habilitar_funcionario_en_zona(self.funcionario, self.zona)

        self.usuario_comun = Usuario.objects.create_user(
            username="comun_web",
            password="clave-segura-pruebas",
        )

        self.turno = generar_turno(
            zona_id=self.zona.id,
            rfc_ciudadano="XAXX010101000",
            nombre_ciudadano="PERSONA CONFIDENCIAL",
        )

        self.cliente = APIClient()

    def test_entrega_token_csrf(self):
        respuesta = self.cliente.get(reverse("api_auth_csrf"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("csrfToken", respuesta.data)
        self.assertTrue(respuesta.data["csrfToken"])

    def test_login_y_logout_funcionario(self):
        url_login = reverse("api_auth_login")

        # Contraseña incorrecta
        resp_mal = self.cliente.post(
            url_login,
            {"username": "func_web", "password": "incorrecta"},
            format="json",
        )
        self.assertEqual(resp_mal.status_code, 401)

        # Usuario sin rol de funcionario
        resp_sin_rol = self.cliente.post(
            url_login,
            {"username": "comun_web", "password": "clave-segura-pruebas"},
            format="json",
        )
        self.assertEqual(resp_sin_rol.status_code, 403)

        # Inicio de sesión válido
        resp_ok = self.cliente.post(
            url_login,
            {"username": "func_web", "password": "clave-segura-pruebas"},
            format="json",
        )
        self.assertEqual(resp_ok.status_code, 200)

        # Acceso al panel con la sesión creada
        resp_panel = self.cliente.get(reverse("api_mi_panel_funcionario"))
        self.assertEqual(resp_panel.status_code, 200)

        # Cierre de sesión
        resp_logout = self.cliente.post(reverse("api_auth_logout"))
        self.assertEqual(resp_logout.status_code, 200)

        resp_panel_despues = self.cliente.get(reverse("api_mi_panel_funcionario"))
        self.assertEqual(resp_panel_despues.status_code, 401)

    def test_estado_publico_turno_no_expone_datos_personales(self):
        url_estado = reverse(
            "api_estado_turno_publico",
            kwargs={"turno_id": self.turno.id},
        )
        respuesta = self.cliente.get(url_estado)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data["folio"], self.turno.folio)
        self.assertEqual(respuesta.data["estado"], "PENDIENTE")
        self.assertNotIn("rfc_ciudadano", respuesta.data)
        self.assertNotIn("nombre_ciudadano", respuesta.data)

    def test_asignacion_y_cambio_estado_con_sesion_real(self):
        # login() pasa por AuthenticationMiddleware (SimpleLazyObject)
        inicio_ok = self.cliente.login(
            username="func_web",
            password="clave-segura-pruebas",
        )
        self.assertTrue(inicio_ok)

        resp_pausa = self.cliente.post(
            reverse("api_cambiar_estado_funcionario"),
            {"estado_operativo": "PAUSADO"},
            format="json",
        )
        self.assertEqual(resp_pausa.status_code, 200)

        # Al pasar a DISPONIBLE con un turno pendiente en su zona, se asigna automáticamente
        resp_estado = self.cliente.post(
            reverse("api_cambiar_estado_funcionario"),
            {"estado_operativo": "DISPONIBLE"},
            format="json",
        )
        self.assertEqual(resp_estado.status_code, 200)
        self.assertEqual(resp_estado.data.get("folio"), self.turno.folio)

