from rest_framework import serializers
from .models import Zona, Turno, Tramite, Requisito, Encuesta, Ventanilla
from .services import generar_turno


def obtener_ventanilla_visible(turno):
    """
    Un turno no debe mostrar una ventanilla antes de ser asignado.
    """
    if (
        turno.estado in ('ASIGNADO', 'ATENDIENDO')
        and turno.ventanilla is not None
    ):
        return turno.ventanilla.nombre

    return None


class ZonaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Zona
        fields = [
            'id',
            'codigo',
            'nombre',
            'estado_operativo',
        ]


class VentanillaSerializer(serializers.ModelSerializer):
    zona_codigo = serializers.CharField(source='zona.codigo', read_only=True)
    zona_nombre = serializers.CharField(source='zona.nombre', read_only=True)
    ocupada = serializers.SerializerMethodField()
    funcionario_username = serializers.CharField(
        source='funcionario_actual.username',
        read_only=True,
        default=None
    )

    class Meta:
        model = Ventanilla
        fields = [
            'id',
            'zona',
            'zona_codigo',
            'zona_nombre',
            'nombre',
            'activa',
            'ocupada',
            'funcionario_username',
        ]

    def get_ocupada(self, obj):
        return obj.funcionario_actual_id is not None


class RequisitoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Requisito
        fields = ['id', 'descripcion', 'obligatorio']


class TramiteSerializer(serializers.ModelSerializer):
    requisitos = RequisitoSerializer(many=True, read_only=True)

    class Meta:
        model = Tramite
        fields = ['id', 'nombre', 'es_otro', 'requisitos']


class TurnoSerializer(serializers.ModelSerializer):
    ventanilla_nombre = serializers.SerializerMethodField()
    tramite_nombre = serializers.CharField(
        source='nombre_tramite_efectivo',
        read_only=True,
    )

    class Meta:
        model = Turno
        fields = [
            'id',
            'folio',
            'zona',
            'tramite',
            'tramite_nombre',
            'tramite_personalizado',
            'estado',
            'ventanilla_nombre',
            'rfc_ciudadano',
            'nombre_ciudadano',
            'telefono_ciudadano',
            'correo_ciudadano',
            'fecha_creacion',
            'fecha_asignacion',
            'fecha_inicio_atencion',
            'fecha_fin_atencion',
            'tiempo_atencion_segundos',
        ]
        read_only_fields = [
            'id',
            'folio',
            'tramite_nombre',
            'estado',
            'ventanilla_nombre',
            'fecha_creacion',
            'fecha_asignacion',
            'fecha_inicio_atencion',
            'fecha_fin_atencion',
            'tiempo_atencion_segundos',
        ]

    def get_ventanilla_nombre(self, obj):
        return obtener_ventanilla_visible(obj)


class EncuestaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Encuesta
        fields = ['id', 'turno', 'respuestas_json', 'fecha_registro']
        read_only_fields = ['id', 'fecha_registro']


class TurnoRegistroSerializer(serializers.Serializer):
    zona = serializers.PrimaryKeyRelatedField(
        queryset=Zona.objects.all()
    )

    tramite = serializers.PrimaryKeyRelatedField(
        queryset=Tramite.objects.all(),
        required=False,
        allow_null=True,
        default=None,
    )

    tramite_personalizado = serializers.CharField(
        max_length=200,
        required=False,
        allow_blank=True,
        default="",
    )

    rfc_ciudadano = serializers.CharField(
        max_length=13,
        required=False,
        default="SIN_RFC",
    )

    nombre_ciudadano = serializers.CharField(
        max_length=150,
        required=False,
        default="SIN_NOMBRE",
    )

    telefono_ciudadano = serializers.CharField(
        max_length=20,
        required=False,
        allow_blank=True,
        default="",
    )

    correo_ciudadano = serializers.EmailField(
        max_length=150,
        required=False,
        allow_blank=True,
        default="",
    )

    def validate(self, attrs):
        zona = attrs["zona"]
        tramite = attrs.get("tramite")
        personalizado = (attrs.get("tramite_personalizado") or "").strip()

        if not zona.estado_operativo:
            raise serializers.ValidationError({
                "zona": "La zona seleccionada no está operativa."
            })

        if tramite is not None:
            if not tramite.estado_disponibilidad:
                raise serializers.ValidationError({
                    "tramite": "El trámite seleccionado no está disponible."
                })

            if not tramite.zonas.filter(id=zona.id).exists():
                raise serializers.ValidationError({
                    "tramite": (
                        "El trámite seleccionado no está disponible "
                        "en esta zona."
                    )
                })

            if getattr(tramite, "es_otro", False) and len(personalizado) < 3:
                raise serializers.ValidationError({
                    "tramite_personalizado": (
                        "Debe especificar el nombre del trámite cuando "
                        "selecciona la opción 'Otro'."
                    )
                })

        return attrs

    def create(self, validated_data):
        tramite_obj = validated_data.get("tramite")
        turno = generar_turno(
            zona_id=validated_data["zona"].id,
            tramite_id=tramite_obj.id if tramite_obj is not None else None,
            rfc_ciudadano=validated_data["rfc_ciudadano"],
            nombre_ciudadano=validated_data["nombre_ciudadano"],
        )

        telefono = (validated_data.get("telefono_ciudadano") or "").strip()
        correo = (validated_data.get("correo_ciudadano") or "").strip().lower()
        personalizado = (
            (validated_data.get("tramite_personalizado") or "").strip().upper()
            if tramite_obj and getattr(tramite_obj, "es_otro", False)
            else ""
        )

        campos_actualizar = []
        if telefono:
            turno.telefono_ciudadano = telefono
            campos_actualizar.append("telefono_ciudadano")
        if correo:
            turno.correo_ciudadano = correo
            campos_actualizar.append("correo_ciudadano")
        if personalizado:
            turno.tramite_personalizado = personalizado
            campos_actualizar.append("tramite_personalizado")

        if campos_actualizar:
            turno.save(update_fields=campos_actualizar)

        return turno


class TurnoPanelSerializer(serializers.ModelSerializer):
    zona_codigo = serializers.CharField(source='zona.codigo', read_only=True)
    zona_nombre = serializers.CharField(source='zona.nombre', read_only=True)
    tramite_nombre = serializers.CharField(
        source='nombre_tramite_efectivo',
        read_only=True,
    )
    requisitos_declarados = serializers.SerializerMethodField()
    ventanilla_nombre = serializers.SerializerMethodField()

    class Meta:
        model = Turno
        fields = [
            'id',
            'folio',
            'zona',
            'zona_codigo',
            'zona_nombre',
            'tramite',
            'tramite_nombre',
            'requisitos_declarados',
            'ventanilla_nombre',
            'rfc_ciudadano',
            'nombre_ciudadano',
            'telefono_ciudadano',
            'correo_ciudadano',
            'estado',
            'fecha_creacion',
            'fecha_asignacion',
            'fecha_inicio_atencion',
            'fecha_fin_atencion',
        ]

    def get_requisitos_declarados(self, obj):
        if not obj.tramite:
            return []

        return list(
            obj.tramite.requisitos.values(
                'id',
                'descripcion',
                'obligatorio'
            )
        )

    def get_ventanilla_nombre(self, obj):
        return obtener_ventanilla_visible(obj)


class TurnoEstadoPublicoSerializer(serializers.ModelSerializer):
    zona_codigo = serializers.CharField(source='zona.codigo', read_only=True)
    zona_nombre = serializers.CharField(source='zona.nombre', read_only=True)
    tramite_nombre = serializers.CharField(
        source='nombre_tramite_efectivo',
        read_only=True,
    )
    ventanilla_nombre = serializers.SerializerMethodField()

    class Meta:
        model = Turno
        fields = [
            'id',
            'folio',
            'estado',
            'zona_codigo',
            'zona_nombre',
            'tramite_nombre',
            'ventanilla_nombre',
            'fecha_creacion',
        ]

    def get_ventanilla_nombre(self, obj):
        return obtener_ventanilla_visible(obj)


class TurnoPantallaSerializer(serializers.ModelSerializer):
    zona_codigo = serializers.CharField(source='zona.codigo', read_only=True)
    zona_nombre = serializers.CharField(source='zona.nombre', read_only=True)
    tramite_nombre = serializers.CharField(
        source='nombre_tramite_efectivo',
        read_only=True,
    )
    ventanilla_nombre = serializers.SerializerMethodField()

    class Meta:
        model = Turno
        fields = [
            'id',
            'folio',
            'zona_codigo',
            'zona_nombre',
            'tramite_nombre',
            'estado',
            'ventanilla_nombre',
            'fecha_creacion',
        ]

    def get_ventanilla_nombre(self, obj):
        return obtener_ventanilla_visible(obj)
