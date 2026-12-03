from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import Zona, Tramite, Turno, ContadorTurno

def validar_solicitud_turno(zona_id, tramite_id):
    """
    Comprueba que la zona y el trámite existan,
    estén disponibles y sean compatibles entre sí.
    """

    try:
        zona = Zona.objects.get(id=zona_id)
    except Zona.DoesNotExist:
        raise ValueError("La zona solicitada no existe.")

    if not zona.estado_operativo:
        raise ValueError("La zona seleccionada no está operativa.")

    tramite = None

    if tramite_id is not None:
        try:
            tramite = Tramite.objects.get(id=tramite_id)
        except Tramite.DoesNotExist:
            raise ValueError("El trámite solicitado no existe.")

        if not tramite.estado_disponibilidad:
            raise ValueError("El trámite seleccionado no está disponible.")

        if not tramite.zonas.filter(id=zona.id).exists():
            raise ValueError(
                "El trámite seleccionado no está disponible en esta zona."
            )

    return zona, tramite

def obtener_siguiente_consecutivo(zona, fecha):
    """
    Obtiene y reserva el siguiente número para una zona y fecha.
    Debe ejecutarse dentro de una transacción.
    """

    contador, creado = ContadorTurno.objects.get_or_create(
        zona=zona,
        fecha=fecha,
        defaults={"ultimo_numero": 0},
    )

    # Bloqueamos el contador antes de modificarlo.
    contador = (
        ContadorTurno.objects
        .select_for_update()
        .get(pk=contador.pk)
    )

    contador.ultimo_numero += 1
    contador.save(update_fields=["ultimo_numero"])

    return contador.ultimo_numero

@transaction.atomic
def generar_turno(zona_id, tramite_id=None, rfc_ciudadano="SIN_RFC",
                  nombre_ciudadano="SIN_NOMBRE"):
    """
    Valida la solicitud y crea un turno con folio único,
    consecutivo diario por zona y estado PENDIENTE.
    """

    # 1. Validar la zona y el trámite solicitados.
    zona, tramite = validar_solicitud_turno(
        zona_id=zona_id,
        tramite_id=tramite_id,
    )

    # 2. Obtener la fecha local configurada en Django.
    fecha = timezone.localdate()

    # 3. Reservar el siguiente consecutivo de esa zona y fecha.
    consecutivo = obtener_siguiente_consecutivo(
        zona=zona,
        fecha=fecha,
    )

    # 4. Construir el folio.
    fecha_folio = fecha.strftime("%y%m%d")
    folio = f"{zona.codigo}-{fecha_folio}-{consecutivo:04d}"

    # 5. Guardar el turno.
    turno = Turno.objects.create(
        folio=folio,
        zona=zona,
        tramite=tramite,
        rfc_ciudadano=rfc_ciudadano,
        nombre_ciudadano=nombre_ciudadano,
        estado="PENDIENTE",
    )

    return turno
