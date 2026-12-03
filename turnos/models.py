
from django.db import models
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver


class Zona(models.Model):
    codigo = models.CharField(
        max_length=10,
        unique=True,
    )
    nombre = models.CharField(max_length=50)
    estado_operativo = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.codigo} - {self.nombre}"


class Tramite(models.Model):
    nombre = models.CharField(max_length=100)
    zonas = models.ManyToManyField(
        Zona,
        related_name='tramites',
    )
    estado_disponibilidad = models.BooleanField(default=True)

    # Identifica la opción genérica "Otro"
    es_otro = models.BooleanField(
        default=False,
        verbose_name="Opción genérica 'Otro'",
    )

    def __str__(self):
        return self.nombre


class Requisito(models.Model):
    tramite = models.ForeignKey(
        Tramite,
        related_name='requisitos',
        on_delete=models.CASCADE,
    )
    descripcion = models.CharField(max_length=200)
    obligatorio = models.BooleanField(default=True)

    def __str__(self):
        return self.descripcion


class Ventanilla(models.Model):
    zona = models.ForeignKey(
        Zona,
        on_delete=models.PROTECT,
        related_name='ventanillas',
    )
    nombre = models.CharField(max_length=50)
    activa = models.BooleanField(default=True)
    funcionario_actual = models.OneToOneField(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='ventanilla_asignada',
    )

    class Meta:
        verbose_name = "Ventanilla"
        verbose_name_plural = "Ventanillas"
        constraints = [
            models.UniqueConstraint(
                fields=['zona', 'nombre'],
                name='unica_ventanilla_por_zona',
            ),
        ]

    def __str__(self):
        return f"{self.nombre} ({self.zona.codigo})"


class Turno(models.Model):
    ESTADOS = (
        ('PENDIENTE', 'Pendiente'),
        ('ASIGNADO', 'Asignado'),
        ('ATENDIENDO', 'Atendiendo'),
        ('ESPERANDO_ENCUESTA', 'Esperando Encuesta'),
        ('CERRADO', 'Cerrado'),
        ('CANCELADO', 'Cancelado'),
    )

    folio = models.CharField(max_length=30, unique=True)

    zona = models.ForeignKey(
        Zona,
        on_delete=models.PROTECT,
    )

    tramite = models.ForeignKey(
        Tramite,
        on_delete=models.CASCADE,
        null=True,
    )

    # Identidad del ciudadano
    rfc_ciudadano = models.CharField(
        max_length=13,
        default='SIN_RFC',
    )
    nombre_ciudadano = models.CharField(
        max_length=150,
        default='SIN_NOMBRE',
    )

    # Datos adicionales del ciudadano
    telefono_ciudadano = models.CharField(
        max_length=20,
        blank=True,
        default="",
        verbose_name="Teléfono del ciudadano",
    )
    correo_ciudadano = models.EmailField(
        max_length=150,
        blank=True,
        default="",
        verbose_name="Correo electrónico del ciudadano",
    )

    # Nombre personalizado cuando se selecciona "Otro"
    tramite_personalizado = models.CharField(
        max_length=200,
        blank=True,
        default="",
        verbose_name="Nombre específico del trámite (Otro)",
    )

    estado = models.CharField(
        max_length=20,
        choices=ESTADOS,
        default='PENDIENTE',
    )

    funcionario_asignado = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    ventanilla = models.ForeignKey(
        Ventanilla,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='turnos',
    )

    fecha_creacion = models.DateTimeField(auto_now_add=True)

    # Tiempos de atención existentes
    fecha_inicio_atencion = models.DateTimeField(
        null=True,
        blank=True,
    )

    fecha_fin_atencion = models.DateTimeField(
        null=True,
        blank=True,
    )

    # Momento exacto en que se asigna una ventanilla
    fecha_asignacion = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Momento de asignación de ventanilla",
    )

    # Duración total de atención en segundos
    tiempo_atencion_segundos = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name="Tiempo de atención (segundos)",
    )

    @property
    def nombre_tramite_efectivo(self) -> str:
        if (
            self.tramite
            and getattr(self.tramite, "es_otro", False)
            and self.tramite_personalizado.strip()
        ):
            return self.tramite_personalizado.strip()

        if self.tramite:
            return self.tramite.nombre

        if self.tramite_personalizado.strip():
            return self.tramite_personalizado.strip()

        return "Sin trámite especificado"

    @property
    def duracion_atencion_segundos_calculada(self):
        if self.tiempo_atencion_segundos is not None:
            return self.tiempo_atencion_segundos

        if self.fecha_asignacion and self.fecha_fin_atencion:
            delta = (
                self.fecha_fin_atencion - self.fecha_asignacion
            ).total_seconds()

            return max(0, int(round(delta)))

        return None

    def __str__(self):
        return f"{self.folio} - {self.rfc_ciudadano}"


class Encuesta(models.Model):
    turno = models.OneToOneField(
        Turno,
        on_delete=models.CASCADE,
        related_name='encuesta',
    )

    respuestas_json = models.JSONField(
        help_text="Almacena las respuestas estructuradas de la encuesta",
    )

    fecha_registro = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Encuesta del turno {self.turno.folio}"


class ContadorTurno(models.Model):
    zona = models.ForeignKey(
        Zona,
        on_delete=models.PROTECT,
        related_name='contadores_turnos',
    )

    fecha = models.DateField()

    ultimo_numero = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['zona', 'fecha'],
                name='unico_contador_por_zona_fecha',
            ),
        ]

    def __str__(self):
        return (
            f"{self.zona.codigo} - "
            f"{self.fecha} - "
            f"{self.ultimo_numero}"
        )


class PerfilFuncionario(models.Model):
    ESTADOS_OPERATIVOS = (
        ('DISPONIBLE', 'Disponible'),
        ('PAUSADO', 'Pausado'),
        ('FUERA_DE_SERVICIO', 'Fuera de servicio'),
    )

    usuario = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='perfil_funcionario',
    )

    zonas = models.ManyToManyField(
        Zona,
        blank=True,
        related_name='funcionarios',
    )

    estado_operativo = models.CharField(
        max_length=20,
        choices=ESTADOS_OPERATIVOS,
        default='DISPONIBLE',
    )

    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Perfil de funcionario"
        verbose_name_plural = "Perfiles de funcionarios"

    def __str__(self):
        return f"Perfil de {self.usuario.username} ({self.estado_operativo})"


# ==========================================================
# TRÁMITE "OTRO" AUTOMÁTICO PARA TODAS LAS ZONAS
# ==========================================================

def asegurar_tramite_otro_para_zona(zona):

    # Buscar si la zona ya tiene un trámite llamado "Otro"
    tramite_otro = (
        Tramite.objects
        .filter(zonas=zona, nombre="Otro")
        .first()
    )

    if tramite_otro:
        if not tramite_otro.es_otro:
            tramite_otro.es_otro = True
            tramite_otro.save(update_fields=["es_otro"])

        if not tramite_otro.estado_disponibilidad:
            tramite_otro.estado_disponibilidad = True
            tramite_otro.save(
                update_fields=["estado_disponibilidad"]
            )

        return tramite_otro

    # Buscar o crear el trámite genérico
    tramite_otro, _ = Tramite.objects.get_or_create(
        nombre="Otro",
        es_otro=True,
        defaults={
            "estado_disponibilidad": True,
        },
    )

    # Asociarlo con la zona correspondiente
    tramite_otro.zonas.add(zona)

    return tramite_otro


# Crear automáticamente "Otro" al registrar una zona nueva
@receiver(post_save, sender=Zona)
def crear_tramite_otro_automatico(sender, instance, created, **kwargs):

    if created:
        asegurar_tramite_otro_para_zona(instance)
