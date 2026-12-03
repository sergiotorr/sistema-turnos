import uuid

from django.http import HttpResponse, JsonResponse
from django.views import View
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.contrib.auth import authenticate, login, logout
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from .models import (
    Encuesta,
    PerfilFuncionario,
    Tramite,
    Turno,
    Zona,
    Ventanilla,
    asegurar_tramite_otro_para_zona,
)

from .serializers import (
    TramiteSerializer,
    TurnoPanelSerializer,
    TurnoRegistroSerializer,
    TurnoEstadoPublicoSerializer,
    TurnoPantallaSerializer,
    VentanillaSerializer,
    TurnoSerializer,
    ZonaSerializer,
)

from .servicios import (
    ESTADOS_QUE_OCUPAN_AL_FUNCIONARIO,
    GRUPO_FUNCIONARIOS,
    asignar_siguiente_turno,
    cambiar_estado_operativo,
    despachar_siguiente_turno_en_zona,
    despachar_turno_a_ventanilla,
    es_usuario_jefe,
    generar_excel_tramites_jefes,
    obtener_indicadores_jefes,
    ocupar_ventanilla,
)


# ============================================================
# MOTOR PARA FUNCIONARIOS
# ============================================================

class AsignarTurnoView(APIView):
    def post(self, request, zona_id):
        if not request.user.is_authenticated:
            return Response(
                {"error": "No autenticado"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        resultado = asignar_siguiente_turno(request.user, zona_id)
        codigo_http = resultado.pop(
            "status_code",
            status.HTTP_200_OK
        )

        return Response(resultado, status=codigo_http)


# ============================================================
# API PARA CIUDADANOS
# ============================================================

class ListaZonasAPIView(APIView):
    def get(self, request):
        zonas = Zona.objects.filter(estado_operativo=True)
        serializer = ZonaSerializer(zonas, many=True)

        return Response(serializer.data)


class CrearTurnoAPIView(APIView):
    def post(self, request):
        confirmacion = request.data.get("confirmacion_requisitos")
        rfc = request.data.get("rfc_ciudadano")
        nombre = request.data.get("nombre_ciudadano")

        # 1. Confirmar que el ciudadano cuenta con los requisitos.
        if confirmacion is not True:
            return Response(
                {
                    "error": (
                        "Debe confirmar que cuenta con los requisitos."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 2. Exigir RFC y nombre completo.
        if not rfc or not str(rfc).strip():
            return Response(
                {"rfc_ciudadano": "El RFC es obligatorio."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not nombre or not str(nombre).strip():
            return Response(
                {
                    "nombre_ciudadano": (
                        "El nombre completo es obligatorio."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 3. Validar los datos con el serializador de registro.
        datos = request.data.copy()
        datos["rfc_ciudadano"] = str(rfc).strip().upper()
        datos["nombre_ciudadano"] = str(nombre).strip().upper()

        if "telefono_ciudadano" in datos and datos["telefono_ciudadano"] is not None:
            datos["telefono_ciudadano"] = str(datos["telefono_ciudadano"]).strip()

        if "correo_ciudadano" in datos and datos["correo_ciudadano"] is not None:
            datos["correo_ciudadano"] = str(datos["correo_ciudadano"]).strip().lower()

        if "tramite_personalizado" in datos and datos["tramite_personalizado"] is not None:
            datos["tramite_personalizado"] = str(datos["tramite_personalizado"]).strip()

        registro = TurnoRegistroSerializer(data=datos)
        registro.is_valid(raise_exception=True)

        # 4. Crear el turno usando el servicio centralizado.
        try:
            nuevo_turno = registro.save()
        except ValueError as error:
            return Response(
                {"error": str(error)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 5. Intentar asignar automáticamente una ventanilla disponible.
        despachar_siguiente_turno_en_zona(nuevo_turno.zona_id)

        # Actualizar el objeto para obtener su estado y ventanilla actuales.
        nuevo_turno.refresh_from_db()

        # 6. Devolver el turno creado.
        respuesta = TurnoSerializer(nuevo_turno)

        return Response(
            respuesta.data,
            status=status.HTTP_201_CREATED,
        )


class TramitesPorZonaAPIView(APIView):
    def get(self, request, zona_id):
        zona = Zona.objects.filter(pk=zona_id, estado_operativo=True).first()
        if zona is not None:
            asegurar_tramite_otro_para_zona(zona)

        tramites = (
            Tramite.objects
            .filter(
                zonas__id=zona_id,
                estado_disponibilidad=True,
            )
            .prefetch_related("requisitos")
            .order_by("es_otro", "nombre", "id")
            .distinct()
        )

        serializer = TramiteSerializer(tramites, many=True)

        return Response(serializer.data)


# ============================================================
# ATENCIÓN DE TURNOS
# ============================================================

class IniciarAtencionAPIView(APIView):
    def post(self, request, turno_id):
        if not request.user.is_authenticated:
            return Response(
                {"error": "No autenticado"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        with transaction.atomic():
            try:
                turno = (
                    Turno.objects
                    .select_for_update()
                    .get(
                        id=turno_id,
                        estado='ASIGNADO',
                        funcionario_asignado=request.user,
                    )
                )

            except Turno.DoesNotExist:
                return Response(
                    {
                        "error": (
                            "Turno no válido, no te pertenece o no está "
                            "en estado asignado."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            turno.estado = 'ATENDIENDO'
            turno.fecha_inicio_atencion = timezone.now()

            turno.save(
                update_fields=[
                    'estado',
                    'fecha_inicio_atencion'
                ]
            )

        return Response(
            {
                "mensaje": "Atención iniciada.",
                "fecha_inicio_atencion": turno.fecha_inicio_atencion,
            }
        )


class FinalizarAtencionAPIView(APIView):
    def post(self, request, turno_id):
        if not request.user.is_authenticated:
            return Response(
                {"error": "No autenticado"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        with transaction.atomic():
            try:
                turno = (
                    Turno.objects
                    .select_for_update()
                    .get(
                        id=turno_id,
                        estado='ATENDIENDO',
                        funcionario_asignado=request.user,
                    )
                )

            except Turno.DoesNotExist:
                return Response(
                    {
                        "error": (
                            "Turno no válido, no te pertenece o no está "
                            "en atención."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Guardar la ventanilla antes de finalizar la atención.
            ventanilla_id = turno.ventanilla_id
            ahora = timezone.now()

            turno.estado = 'ESPERANDO_ENCUESTA'
            turno.fecha_fin_atencion = ahora
            campos_actualizar = ['estado', 'fecha_fin_atencion']

            if turno.fecha_asignacion is not None:
                delta = (ahora - turno.fecha_asignacion).total_seconds()
                turno.tiempo_atencion_segundos = max(0, int(round(delta)))
                campos_actualizar.append('tiempo_atencion_segundos')

            turno.save(update_fields=campos_actualizar)

        # Despachar el siguiente turno a la ventanilla liberada.
        if ventanilla_id is not None:
            despachar_turno_a_ventanilla(ventanilla_id)

        return Response(
            {
                "mensaje": (
                    "Atención finalizada. Esperando encuesta del ciudadano."
                )
            }
        )


# ============================================================
# ENCUESTAS
# ============================================================

class RegistrarEncuestaAPIView(APIView):
    def post(self, request, turno_id):
        with transaction.atomic():
            try:
                turno = (
                    Turno.objects
                    .select_for_update()
                    .get(
                        id=turno_id,
                        estado='ESPERANDO_ENCUESTA'
                    )
                )

            except Turno.DoesNotExist:
                return Response(
                    {
                        "error": (
                            "El turno no está habilitado para recibir encuestas."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            respuestas = request.data.get('respuestas_json')

            if not respuestas:
                return Response(
                    {"error": "Las respuestas son obligatorias."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            Encuesta.objects.create(
                turno=turno,
                respuestas_json=respuestas
            )

            turno.estado = 'CERRADO'
            turno.save(update_fields=['estado'])

        return Response(
            {
                "mensaje": (
                    "Encuesta registrada y turno cerrado exitosamente."
                )
            },
            status=status.HTTP_201_CREATED,
        )


class OmitirEncuestaAPIView(APIView):
    def post(self, request, turno_id):
        if not request.user.is_authenticated:
            return Response(
                {"error": "No autenticado"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        with transaction.atomic():
            try:
                turno = (
                    Turno.objects
                    .select_for_update()
                    .get(
                        id=turno_id,
                        estado='ESPERANDO_ENCUESTA',
                        funcionario_asignado=request.user,
                    )
                )

            except Turno.DoesNotExist:
                return Response(
                    {
                        "error": (
                            "Turno no válido, no te pertenece o no está "
                            "esperando encuesta."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            turno.estado = 'CERRADO'
            turno.save(update_fields=['estado'])

        return Response(
            {
                "mensaje": (
                    "Encuesta omitida. Turno cerrado sin encuesta."
                )
            }
        )


# ============================================================
# PANEL DEL FUNCIONARIO
# ============================================================

class MiPanelFuncionarioAPIView(APIView):
    def get(self, request):
        if not request.user.is_authenticated:
            return Response(
                {"error": "No autenticado"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not request.user.groups.filter(
            name=GRUPO_FUNCIONARIOS
        ).exists():
            return Response(
                {
                    "error": (
                        "El usuario no pertenece al grupo Funcionarios."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            perfil = PerfilFuncionario.objects.get(
                usuario=request.user
            )

        except PerfilFuncionario.DoesNotExist:
            return Response(
                {
                    "error": (
                        "El usuario no tiene un perfil de funcionario configurado."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        if not perfil.activo:
            return Response(
                {
                    "error": (
                        "El perfil del funcionario se encuentra inactivo."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        turno_activo = (
            Turno.objects
            .select_related('zona', 'tramite', 'ventanilla')
            .prefetch_related('tramite__requisitos')
            .filter(
                funcionario_asignado=request.user,
                estado__in=ESTADOS_QUE_OCUPAN_AL_FUNCIONARIO,
            )
            .first()
        )

        estado_operativo_actual = (
            'ATENDIENDO'
            if turno_activo
            else perfil.estado_operativo
        )

        ventanilla_actual = (
            Ventanilla.objects
            .select_related('zona')
            .filter(
                funcionario_actual=request.user,
                activa=True,
            )
            .first()
        )

        ventanillas_disponibles = (
            Ventanilla.objects
            .select_related('zona', 'funcionario_actual')
            .filter(
                zona__in=perfil.zonas.all(),
                activa=True,
            )
            .filter(
                Q(funcionario_actual__isnull=True)
                | Q(funcionario_actual=request.user)
            )
            .order_by('zona__nombre', 'nombre')
        )

        zonas_autorizadas = ZonaSerializer(
            perfil.zonas.filter(estado_operativo=True),
            many=True,
        ).data

        historial = (
            Turno.objects
            .select_related('zona', 'tramite', 'ventanilla')
            .prefetch_related('tramite__requisitos')
            .filter(
                funcionario_asignado=request.user,
                estado='CERRADO',
            )
            .order_by('-fecha_fin_atencion', '-id')[:10]
        )

        turnos_esperando_encuesta = (
            Turno.objects
            .select_related('zona', 'tramite', 'ventanilla')
            .prefetch_related('tramite__requisitos')
            .filter(
                funcionario_asignado=request.user,
                estado='ESPERANDO_ENCUESTA',
            )
            .order_by('-fecha_fin_atencion', '-id')[:10]
        )

        nombre_completo = (
            f"{request.user.first_name} {request.user.last_name}".strip()
            or request.user.username
        )

        return Response(
            {
                "funcionario": {
                    "id": request.user.id,
                    "username": request.user.username,
                    "nombre_completo": nombre_completo,
                },
                "estado_operativo": estado_operativo_actual,
                "zonas_autorizadas": zonas_autorizadas,
                "ventanilla_actual": (
                    VentanillaSerializer(ventanilla_actual).data
                    if ventanilla_actual
                    else None
                ),
                "ventanillas_disponibles": VentanillaSerializer(
                    ventanillas_disponibles,
                    many=True,
                ).data,
                "turno_activo": (
                    TurnoPanelSerializer(turno_activo).data
                    if turno_activo
                    else None
                ),
                "turnos_esperando_encuesta": TurnoPanelSerializer(
                    turnos_esperando_encuesta,
                    many=True,
                ).data,
                "historial_reciente": TurnoPanelSerializer(
                    historial,
                    many=True,
                ).data,
            }
        )


# ============================================================
# OCUPAR VENTANILLAS
# ============================================================

class OcuparVentanillaAPIView(APIView):
    def post(self, request, ventanilla_id):
        if not request.user.is_authenticated:
            return Response(
                {"error": "No autenticado"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        resultado = ocupar_ventanilla(
            request.user,
            ventanilla_id
        )

        codigo_http = resultado.pop(
            "status_code",
            status.HTTP_200_OK
        )

        return Response(
            resultado,
            status=codigo_http
        )


# ============================================================
# PANTALLA PÚBLICA DE TURNOS
# ============================================================

class PantallaTurnosAPIView(APIView):
    def get(self, request):
        zona_param = request.query_params.get(
            "zona",
            ""
        ).strip()

        base_qs = Turno.objects.select_related(
            "zona",
            "tramite",
            "ventanilla",
        )

        if zona_param:
            if zona_param.isdigit():
                base_qs = base_qs.filter(
                    zona_id=int(zona_param)
                )
            else:
                base_qs = base_qs.filter(
                    zona__codigo__iexact=zona_param
                )

        en_atencion_qs = (
            base_qs
            .filter(
                estado__in=("ASIGNADO", "ATENDIENDO"),
                ventanilla__isnull=False,
            )
            .order_by(
                "-fecha_inicio_atencion",
                "-id"
            )
        )

        pendientes_qs = (
            base_qs
            .filter(estado="PENDIENTE")
            .order_by(
                "fecha_creacion",
                "id"
            )
        )

        proximos_qs = pendientes_qs[:5]

        return Response(
            {
                "en_atencion": TurnoPantallaSerializer(
                    en_atencion_qs,
                    many=True,
                ).data,
                "proximos_turnos": TurnoPantallaSerializer(
                    proximos_qs,
                    many=True,
                ).data,
                "en_espera": TurnoPantallaSerializer(
                    pendientes_qs,
                    many=True,
                ).data,
            }
        )


# ============================================================
# ESTADO OPERATIVO DEL FUNCIONARIO
# ============================================================

class CambiarEstadoFuncionarioAPIView(APIView):
    def post(self, request):
        if not request.user.is_authenticated:
            return Response(
                {"error": "No autenticado"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        nuevo_estado = request.data.get(
            "estado_operativo"
        )

        resultado = cambiar_estado_operativo(
            request.user,
            nuevo_estado
        )

        codigo_http = resultado.pop(
            "status_code",
            status.HTTP_200_OK
        )

        return Response(
            resultado,
            status=codigo_http
        )


# ============================================================
# TOKEN CSRF
# ============================================================

@method_decorator(ensure_csrf_cookie, name="dispatch")
class CSRFTokenAPIView(APIView):
    def get(self, request):
        return Response(
            {"csrfToken": get_token(request)}
        )


# ============================================================
# AUTENTICACIÓN DE FUNCIONARIOS
# ============================================================

class LoginFuncionarioAPIView(APIView):
    def post(self, request):
        username = str(
            request.data.get("username", "")
        ).strip()

        password = str(
            request.data.get("password", "")
        )

        if not username or not password:
            return Response(
                {
                    "error": "Debe ingresar usuario y contraseña."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        usuario = authenticate(
            request,
            username=username,
            password=password
        )

        if usuario is None:
            return Response(
                {"error": "Credenciales inválidas."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not usuario.groups.filter(
            name=GRUPO_FUNCIONARIOS
        ).exists():
            return Response(
                {
                    "error": (
                        "El usuario no pertenece al grupo Funcionarios."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            perfil = PerfilFuncionario.objects.get(
                usuario=usuario
            )

        except PerfilFuncionario.DoesNotExist:
            return Response(
                {
                    "error": (
                        "El usuario no tiene un perfil de funcionario configurado."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        if not perfil.activo:
            return Response(
                {
                    "error": (
                        "El perfil del funcionario se encuentra inactivo."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        login(request, usuario)

        return Response(
            {
                "mensaje": "Sesión iniciada correctamente.",
                "username": usuario.username,
            }
        )


class LogoutFuncionarioAPIView(APIView):
    def post(self, request):
        logout(request)

        return Response(
            {"mensaje": "Sesión cerrada correctamente."}
        )


# ============================================================
# CONSULTA PÚBLICA DEL ESTADO DE UN TURNO
# ============================================================

class EstadoTurnoPublicoAPIView(APIView):
    def get(self, request, turno_id):
        try:
            turno = (
                Turno.objects
                .select_related(
                    'zona',
                    'tramite',
                    'ventanilla'
                )
                .get(id=turno_id)
            )

        except Turno.DoesNotExist:
            return Response(
                {"error": "Turno no encontrado."},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = TurnoEstadoPublicoSerializer(turno)

        return Response(serializer.data)


# ============================================================
# ENTORNO INDEPENDIENTE PARA JEFES (INDICADORES Y EXCEL)
# ============================================================

class LoginJefeAPIView(APIView):
    def post(self, request):
        username = str(request.data.get("username", "")).strip()
        password = str(request.data.get("password", ""))

        if not username or not password:
            return Response(
                {"error": "Debe ingresar usuario y contraseña."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        usuario = authenticate(request, username=username, password=password)
        if usuario is None:
            return Response(
                {"error": "Credenciales inválidas."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not es_usuario_jefe(usuario):
            return Response(
                {"error": "El usuario no pertenece al grupo Jefes."},
                status=status.HTTP_403_FORBIDDEN,
            )

        login(request, usuario)
        nombre_completo = (
            f"{usuario.first_name} {usuario.last_name}".strip()
            or usuario.username
        )
        return Response(
            {
                "mensaje": "Sesión directiva iniciada correctamente.",
                "username": usuario.username,
                "nombre_completo": nombre_completo,
            }
        )


class LogoutJefeAPIView(APIView):
    def post(self, request):
        logout(request)
        return Response({"mensaje": "Sesión directiva cerrada correctamente."})


class IndicadoresJefesAPIView(APIView):
    def get(self, request):
        if not request.user.is_authenticated:
            return Response(
                {"error": "No autenticado"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not es_usuario_jefe(request.user):
            return Response(
                {"error": "Acceso restringido exclusivamente al grupo Jefes."},
                status=status.HTTP_403_FORBIDDEN,
            )

        zona_param = request.query_params.get("zona_id", "").strip()
        zona_id = int(zona_param) if zona_param.isdigit() else None

        datos = obtener_indicadores_jefes(zona_id=zona_id)
        if datos is None:
            return Response(
                {"error": "La zona especificada no existe."},
                status=status.HTTP_404_NOT_FOUND,
            )

        nombre_completo = (
            f"{request.user.first_name} {request.user.last_name}".strip()
            or request.user.username
        )
        datos["jefe"] = {
            "username": request.user.username,
            "nombre_completo": nombre_completo,
        }
        return Response(datos)


class ExportarExcelJefesAPIView(APIView):
    def get(self, request):
        if not request.user.is_authenticated:
            return Response(
                {"error": "No autenticado"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not es_usuario_jefe(request.user):
            return Response(
                {"error": "Acceso restringido exclusivamente al grupo Jefes."},
                status=status.HTTP_403_FORBIDDEN,
            )

        zona_param = request.query_params.get("zona_id", "").strip()
        zona_id = int(zona_param) if zona_param.isdigit() else None

        try:
            archivo_buffer, nombre_archivo = generar_excel_tramites_jefes(
                zona_id=zona_id
            )
        except ValueError as error:
            return Response(
                {"error": str(error)},
                status=status.HTTP_404_NOT_FOUND,
            )

        response = HttpResponse(
            archivo_buffer.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = f'attachment; filename="{nombre_archivo}"'
        return response
