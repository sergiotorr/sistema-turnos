from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from turnos.models import PerfilFuncionario, Turno, Zona
from turnos.services import generar_turno
from turnos.servicios import GRUPO_FUNCIONARIOS, habilitar_funcionario_en_zona


class PermisosAsignacionTests(TestCase):
    def setUp(self):
        Usuario = get_user_model()

        self.zona_a = Zona.objects.create(
            codigo="ZA",
            nombre="Zona A",
            estado_operativo=True,
        )
        self.zona_b = Zona.objects.create(
            codigo="ZB",
            nombre="Zona B",
            estado_operativo=True,
        )
        self.zona_inactiva = Zona.objects.create(
            codigo="ZI",
            nombre="Zona Inactiva",
            estado_operativo=False,
        )

        self.turno_a = generar_turno(
            zona_id=self.zona_a.id,
            nombre_ciudadano="CIUDADANO ZONA A",
        )
        self.turno_b = generar_turno(
            zona_id=self.zona_b.id,
            nombre_ciudadano="CIUDADANO ZONA B",
        )

        self.usuario_sin_grupo = Usuario.objects.create_user(
            username="usuario_comun",
            password="clave-temporal-pruebas",
        )
        self.funcionario_a = Usuario.objects.create_user(
            username="funcionario_zona_a",
            password="clave-temporal-pruebas",
        )
        habilitar_funcionario_en_zona(self.funcionario_a, self.zona_a)

        self.cliente = APIClient()

    def test_requiere_autenticacion(self):
        url = reverse("asignar_turno", kwargs={"zona_id": self.zona_a.id})
        respuesta = self.cliente.post(url)
        self.assertEqual(respuesta.status_code, 401)

    def test_rechaza_usuario_fuera_de_grupo_funcionarios(self):
        # Aunque tenga perfil y zona, sin el grupo debe ser rechazado.
        perfil = PerfilFuncionario.objects.create(
            usuario=self.usuario_sin_grupo,
            activo=True,
        )
        perfil.zonas.add(self.zona_a)

        self.cliente.force_authenticate(user=self.usuario_sin_grupo)
        url = reverse("asignar_turno", kwargs={"zona_id": self.zona_a.id})
        respuesta = self.cliente.post(url)

        self.assertEqual(respuesta.status_code, 403)
        self.turno_a.refresh_from_db()
        self.assertEqual(self.turno_a.estado, "PENDIENTE")

    def test_rechaza_funcionario_sin_perfil(self):
        Usuario = get_user_model()
        sin_perfil = Usuario.objects.create_user(
            username="sin_perfil",
            password="clave-temporal-pruebas",
        )
        grupo, _ = Group.objects.get_or_create(name=GRUPO_FUNCIONARIOS)
        sin_perfil.groups.add(grupo)

        self.cliente.force_authenticate(user=sin_perfil)
        url = reverse("asignar_turno", kwargs={"zona_id": self.zona_a.id})
        respuesta = self.cliente.post(url)

        self.assertEqual(respuesta.status_code, 403)

    def test_rechaza_funcionario_con_perfil_inactivo(self):
        PerfilFuncionario.objects.filter(usuario=self.funcionario_a).update(
            activo=False
        )

        self.cliente.force_authenticate(user=self.funcionario_a)
        url = reverse("asignar_turno", kwargs={"zona_id": self.zona_a.id})
        respuesta = self.cliente.post(url)

        self.assertEqual(respuesta.status_code, 403)
        self.turno_a.refresh_from_db()
        self.assertEqual(self.turno_a.estado, "PENDIENTE")

    def test_rechaza_zona_no_autorizada_para_el_funcionario(self):
        self.cliente.force_authenticate(user=self.funcionario_a)
        url = reverse("asignar_turno", kwargs={"zona_id": self.zona_b.id})
        respuesta = self.cliente.post(url)

        self.assertEqual(respuesta.status_code, 403)
        self.turno_b.refresh_from_db()
        self.assertEqual(self.turno_b.estado, "PENDIENTE")

    def test_permite_asignar_en_zona_autorizada(self):
        self.cliente.force_authenticate(user=self.funcionario_a)
        url = reverse("asignar_turno", kwargs={"zona_id": self.zona_a.id})
        respuesta = self.cliente.post(url)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data.get("folio"), self.turno_a.folio)
        self.turno_a.refresh_from_db()
        self.assertEqual(self.turno_a.estado, "ASIGNADO")
        self.assertEqual(self.turno_a.funcionario_asignado, self.funcionario_a)

    def test_zona_inexistente_e_inactiva(self):
        self.cliente.force_authenticate(user=self.funcionario_a)

        resp_inexistente = self.cliente.post(
            reverse("asignar_turno", kwargs={"zona_id": 999999})
        )
        self.assertEqual(resp_inexistente.status_code, 404)

        resp_inactiva = self.cliente.post(
            reverse("asignar_turno", kwargs={"zona_id": self.zona_inactiva.id})
        )
        self.assertEqual(resp_inactiva.status_code, 400)
