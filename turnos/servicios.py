from io import BytesIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import transaction
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from turnos.models import PerfilFuncionario, Turno, Ventanilla, Zona

GRUPO_FUNCIONARIOS = "Funcionarios"
GRUPO_JEFES = "Jefes"

# Al concluir la atención (ESPERANDO_ENCUESTA), la ventanilla queda libre
# inmediatamente para atender al siguiente ciudadano.
ESTADOS_QUE_OCUPAN_AL_FUNCIONARIO = (
    "ASIGNADO",
    "ATENDIENDO",
)

ESTADOS_OPERATIVOS_MANUALES = (
    "DISPONIBLE",
    "PAUSADO",
    "FUERA_DE_SERVICIO",
)

ESTADOS_ATENCION_CONCLUIDA = (
    "ESPERANDO_ENCUESTA",
    "CERRADO",
)


def habilitar_funcionario_en_zona(usuario, zona):
    """
    Asigna el grupo Funcionarios al usuario, habilita la zona en su perfil
    y le asigna una ventanilla disponible en esa zona si aún no tiene una.
    """
    grupo, _ = Group.objects.get_or_create(name=GRUPO_FUNCIONARIOS)
    usuario.groups.add(grupo)

    perfil, _ = PerfilFuncionario.objects.get_or_create(
        usuario=usuario,
        defaults={"activo": True, "estado_operativo": "DISPONIBLE"},
    )
    if not perfil.activo:
        perfil.activo = True
        perfil.save(update_fields=["activo"])

    perfil.zonas.add(zona)

    ventanilla_actual = Ventanilla.objects.filter(funcionario_actual=usuario).first()
    if ventanilla_actual is None:
        ventanilla_libre = (
            Ventanilla.objects
            .filter(zona=zona, activa=True, funcionario_actual__isnull=True)
            .order_by("id")
            .first()
        )
        if ventanilla_libre is None:
            siguiente_num = Ventanilla.objects.filter(zona=zona).count() + 1
            ventanilla_libre = Ventanilla.objects.create(
                zona=zona,
                nombre=f"Ventanilla {siguiente_num}",
                activa=True,
            )
        ventanilla_libre.funcionario_actual = usuario
        ventanilla_libre.save(update_fields=["funcionario_actual"])

    return perfil


def despachar_turno_a_ventanilla(ventanilla_id):
    """
    Si la ventanilla y su funcionario asignado están activos y disponibles,
    toma el turno PENDIENTE más antiguo de su zona y lo asigna atómicamente.
    Mantiene el orden estricto de bloqueo: Usuario -> Ventanilla -> Turno.
    """
    funcionario_id = (
        Ventanilla.objects
        .filter(pk=ventanilla_id)
        .values_list("funcionario_actual_id", flat=True)
        .first()
    )
    if funcionario_id is None:
        return None

    Usuario = get_user_model()
    with transaction.atomic():
        funcionario = (
            Usuario.objects
            .select_for_update()
            .filter(pk=funcionario_id)
            .first()
        )
        if funcionario is None:
            return None

        ventanilla = (
            Ventanilla.objects
            .select_for_update(of=("self",))
            .select_related("zona")
            .filter(pk=ventanilla_id, funcionario_actual=funcionario)
            .first()
        )

        if not ventanilla or not ventanilla.activa or not ventanilla.zona.estado_operativo:
            return None

        if not funcionario.groups.filter(name=GRUPO_FUNCIONARIOS).exists():
            return None

        perfil = PerfilFuncionario.objects.filter(usuario=funcionario).first()
        if (
            not perfil
            or not perfil.activo
            or perfil.estado_operativo != "DISPONIBLE"
            or not perfil.zonas.filter(pk=ventanilla.zona_id).exists()
        ):
            return None

        ventanilla_ocupada = Turno.objects.filter(
            ventanilla=ventanilla,
            estado__in=ESTADOS_QUE_OCUPAN_AL_FUNCIONARIO,
        ).exists()
        if ventanilla_ocupada:
            return None

        funcionario_ocupado = Turno.objects.filter(
            funcionario_asignado=funcionario,
            estado__in=ESTADOS_QUE_OCUPAN_AL_FUNCIONARIO,
        ).exists()
        if funcionario_ocupado:
            return None

        turno = (
            Turno.objects
            .select_for_update(skip_locked=True)
            .filter(
                zona_id=ventanilla.zona_id,
                estado="PENDIENTE",
            )
            .order_by("fecha_creacion", "pk")
            .first()
        )

        if not turno:
            return None

        turno.estado = "ASIGNADO"
        turno.ventanilla = ventanilla
        turno.funcionario_asignado = funcionario
        turno.fecha_asignacion = timezone.now()
        turno.save(
            update_fields=[
                "estado",
                "ventanilla",
                "funcionario_asignado",
                "fecha_asignacion",
            ]
        )
        return turno


def despachar_siguiente_turno_en_zona(zona_id):
    """
    Recorre las ventanillas activas y disponibles de una zona y les asigna
    automáticamente los turnos pendientes en orden de llegada.
    """
    ventanillas_candidatas = list(
        Ventanilla.objects
        .filter(
            zona_id=zona_id,
            activa=True,
            zona__estado_operativo=True,
            funcionario_actual__isnull=False,
            funcionario_actual__perfil_funcionario__activo=True,
            funcionario_actual__perfil_funcionario__estado_operativo="DISPONIBLE",
        )
        .exclude(
            turnos__estado__in=ESTADOS_QUE_OCUPAN_AL_FUNCIONARIO,
        )
        .order_by("id")
        .values_list("id", flat=True)
        .distinct()
    )

    asignados = []
    for ventanilla_id in ventanillas_candidatas:
        if not Turno.objects.filter(zona_id=zona_id, estado="PENDIENTE").exists():
            break
        turno = despachar_turno_a_ventanilla(ventanilla_id)
        if turno is not None:
            asignados.append(turno)

    return asignados


def ocupar_ventanilla(funcionario, ventanilla_id):
    """
    Asocia a un funcionario autorizado con una ventanilla libre de su zona
    e intenta asignarle inmediatamente un turno pendiente.
    """
    Usuario = get_user_model()
    with transaction.atomic():
        funcionario = Usuario.objects.select_for_update().get(pk=funcionario.pk)

        if not funcionario.groups.filter(name=GRUPO_FUNCIONARIOS).exists():
            return {
                "error": "El usuario no pertenece al grupo Funcionarios.",
                "status_code": 403,
            }

        perfil = PerfilFuncionario.objects.filter(usuario=funcionario).first()
        if not perfil or not perfil.activo:
            return {
                "error": "El perfil del funcionario no está activo.",
                "status_code": 403,
            }

        tiene_turno_activo = Turno.objects.filter(
            funcionario_asignado=funcionario,
            estado__in=ESTADOS_QUE_OCUPAN_AL_FUNCIONARIO,
        ).exists()
        if tiene_turno_activo:
            return {
                "error": "No puedes cambiar de ventanilla mientras tienes un turno activo.",
                "status_code": 409,
            }

        ventanilla = (
            Ventanilla.objects
            .select_for_update()
            .select_related("zona")
            .filter(pk=ventanilla_id)
            .first()
        )
        if not ventanilla:
            return {
                "error": "La ventanilla especificada no existe.",
                "status_code": 404,
            }

        if not ventanilla.activa or not ventanilla.zona.estado_operativo:
            return {
                "error": "La ventanilla o su zona no se encuentran operativas.",
                "status_code": 400,
            }

        if not perfil.zonas.filter(pk=ventanilla.zona_id).exists():
            return {
                "error": "No tienes autorización para operar ventanillas de esta zona.",
                "status_code": 403,
            }

        if ventanilla.funcionario_actual_id not in (None, funcionario.id):
            return {
                "error": "Esta ventanilla ya está ocupada por otro funcionario.",
                "status_code": 409,
            }

        Ventanilla.objects.filter(funcionario_actual=funcionario).exclude(
            pk=ventanilla.pk
        ).update(funcionario_actual=None)

        ventanilla.funcionario_actual = funcionario
        ventanilla.save(update_fields=["funcionario_actual"])

        if perfil.estado_operativo == "FUERA_DE_SERVICIO":
            perfil.estado_operativo = "DISPONIBLE"
            perfil.save(update_fields=["estado_operativo"])

    turno_asignado = despachar_turno_a_ventanilla(ventanilla.id)
    respuesta = {
        "mensaje": f"Ventanilla {ventanilla.nombre} activada.",
        "ventanilla": ventanilla.nombre,
        "status_code": 200,
    }
    if turno_asignado:
        respuesta["folio"] = turno_asignado.folio
    return respuesta


def cambiar_estado_operativo(funcionario, nuevo_estado):
    """
    Cambia el estado operativo manual del funcionario. Si pasa a DISPONIBLE
    y tiene ventanilla asignada, dispara la asignación automática; si pasa a
    FUERA_DE_SERVICIO, libera la ventanilla.
    """
    if nuevo_estado not in ESTADOS_OPERATIVOS_MANUALES:
        return {
            "error": (
                "Estado operativo no válido. Opciones permitidas: "
                "DISPONIBLE, PAUSADO, FUERA_DE_SERVICIO."
            ),
            "status_code": 400,
        }

    Usuario = get_user_model()
    ventanilla_id = None

    with transaction.atomic():
        funcionario = Usuario.objects.select_for_update().get(pk=funcionario.pk)

        if not funcionario.groups.filter(name=GRUPO_FUNCIONARIOS).exists():
            return {
                "error": "El usuario no pertenece al grupo Funcionarios.",
                "status_code": 403,
            }

        try:
            perfil = PerfilFuncionario.objects.get(usuario=funcionario)
        except PerfilFuncionario.DoesNotExist:
            return {
                "error": "El usuario no tiene un perfil de funcionario configurado.",
                "status_code": 403,
            }

        if not perfil.activo:
            return {
                "error": "El perfil del funcionario se encuentra inactivo.",
                "status_code": 403,
            }

        tiene_turno_activo = Turno.objects.filter(
            funcionario_asignado=funcionario,
            estado__in=ESTADOS_QUE_OCUPAN_AL_FUNCIONARIO,
        ).exists()

        if tiene_turno_activo:
            return {
                "error": "No puedes cambiar tu estado mientras tienes un turno activo.",
                "status_code": 409,
            }

        perfil.estado_operativo = nuevo_estado
        perfil.save(update_fields=["estado_operativo"])

        ventanilla = Ventanilla.objects.filter(funcionario_actual=funcionario).first()
        if nuevo_estado == "FUERA_DE_SERVICIO":
            if ventanilla:
                ventanilla.funcionario_actual = None
                ventanilla.save(update_fields=["funcionario_actual"])
        elif nuevo_estado == "DISPONIBLE":
            if ventanilla is None:
                ventanilla = (
                    Ventanilla.objects
                    .select_for_update(skip_locked=True)
                    .filter(
                        zona__in=perfil.zonas.all(),
                        activa=True,
                        zona__estado_operativo=True,
                        funcionario_actual__isnull=True,
                    )
                    .order_by("id")
                    .first()
                )
                if ventanilla is not None:
                    ventanilla.funcionario_actual = funcionario
                    ventanilla.save(update_fields=["funcionario_actual"])
            if ventanilla is not None:
                ventanilla_id = ventanilla.id

    turno_asignado = None
    if ventanilla_id is not None:
        turno_asignado = despachar_turno_a_ventanilla(ventanilla_id)

    resultado = {
        "mensaje": "Estado operativo actualizado.",
        "estado_operativo": nuevo_estado,
        "status_code": 200,
    }
    if turno_asignado:
        resultado["folio"] = turno_asignado.folio
        resultado["ventanilla"] = turno_asignado.ventanilla.nombre
    return resultado


def asignar_siguiente_turno(funcionario, zona_id):
    """
    Asigna el siguiente turno pendiente de una zona a la ventanilla
    operada por el funcionario autorizado, garantizando exclusión mutua
    mediante el orden estricto de bloqueo: Usuario -> Ventanilla -> Turno.
    """
    try:
        zona = Zona.objects.get(pk=zona_id)
    except Zona.DoesNotExist:
        return {
            "error": "La zona especificada no existe.",
            "status_code": 404,
        }

    if not zona.estado_operativo:
        return {
            "error": "La zona no se encuentra operativa.",
            "status_code": 400,
        }

    Usuario = get_user_model()
    with transaction.atomic():
        funcionario = Usuario.objects.select_for_update().get(pk=funcionario.pk)

        if not funcionario.groups.filter(name=GRUPO_FUNCIONARIOS).exists():
            return {
                "error": "El usuario no pertenece al grupo Funcionarios.",
                "status_code": 403,
            }

        try:
            perfil = PerfilFuncionario.objects.get(usuario=funcionario)
        except PerfilFuncionario.DoesNotExist:
            return {
                "error": "El usuario no tiene un perfil de funcionario configurado.",
                "status_code": 403,
            }

        if not perfil.activo:
            return {
                "error": "El perfil del funcionario se encuentra inactivo.",
                "status_code": 403,
            }

        if not perfil.zonas.filter(pk=zona.pk).exists():
            return {
                "error": "El funcionario no tiene autorización para atender esta zona.",
                "status_code": 403,
            }

        tiene_turno_activo = Turno.objects.filter(
            funcionario_asignado=funcionario,
            estado__in=ESTADOS_QUE_OCUPAN_AL_FUNCIONARIO,
        ).exists()

        if tiene_turno_activo:
            return {
                "error": "El funcionario ya tiene un turno activo.",
                "status_code": 409,
            }

        if perfil.estado_operativo != "DISPONIBLE":
            return {
                "error": (
                    f"El funcionario no está disponible "
                    f"(estado actual: {perfil.estado_operativo})."
                ),
                "status_code": 409,
            }

        ventanilla = (
            Ventanilla.objects
            .select_for_update(of=("self",))
            .filter(funcionario_actual=funcionario, zona=zona, activa=True)
            .first()
        )
        if ventanilla is None:
            ventanilla = (
                Ventanilla.objects
                .select_for_update(of=("self",), skip_locked=True)
                .filter(zona=zona, activa=True, funcionario_actual__isnull=True)
                .order_by("id")
                .first()
            )
            if ventanilla is None:
                return {
                    "error": "No hay ventanillas disponibles en esta zona para operar.",
                    "status_code": 409,
                }
            Ventanilla.objects.filter(funcionario_actual=funcionario).update(
                funcionario_actual=None
            )
            ventanilla.funcionario_actual = funcionario
            ventanilla.save(update_fields=["funcionario_actual"])

        ventanilla_ocupada = Turno.objects.filter(
            ventanilla=ventanilla,
            estado__in=ESTADOS_QUE_OCUPAN_AL_FUNCIONARIO,
        ).exists()
        if ventanilla_ocupada:
            return {
                "error": "La ventanilla ya tiene un turno activo.",
                "status_code": 409,
            }

        turno = (
            Turno.objects
            .select_for_update(skip_locked=True)
            .filter(
                zona_id=zona.pk,
                estado="PENDIENTE",
            )
            .order_by("fecha_creacion", "pk")
            .first()
        )

        if not turno:
            return {
                "mensaje": "No hay turnos pendientes en esta zona.",
                "status_code": 200,
            }

        turno.estado = "ASIGNADO"
        turno.ventanilla = ventanilla
        turno.funcionario_asignado = funcionario
        turno.fecha_asignacion = timezone.now()
        turno.save(
            update_fields=[
                "estado",
                "ventanilla",
                "funcionario_asignado",
                "fecha_asignacion",
            ]
        )

        return {
            "mensaje": "Turno asignado exitosamente",
            "folio": turno.folio,
            "ventanilla": ventanilla.nombre,
            "status_code": 200,
        }


# =========================================================
# MÓDULO DIRECTIVO (JEFES): TIEMPOS DE ATENCIÓN Y EXCEL
# =========================================================


def es_usuario_jefe(usuario) -> bool:
    if not usuario or not usuario.is_authenticated:
        return False
    return usuario.is_superuser or usuario.groups.filter(name=GRUPO_JEFES).exists()


def _formatear_segundos(segundos) -> str:
    if segundos is None:
        return "N/D"
    total = int(round(segundos))
    minutos, segs = divmod(total, 60)
    horas, minutos = divmod(minutos, 60)
    if horas > 0:
        return f"{horas}h {minutos:02d}m {segs:02d}s"
    return f"{minutos}m {segs:02d}s"


def obtener_indicadores_jefes(zona_id=None):
    zonas_qs = Zona.objects.all().order_by("nombre")
    zona_obj = None
    if zona_id is not None:
        zona_obj = Zona.objects.filter(pk=zona_id).first()
        if zona_obj is None:
            return None

    turnos_qs = (
        Turno.objects
        .select_related("zona", "tramite", "ventanilla", "funcionario_asignado")
        .filter(estado__in=ESTADOS_ATENCION_CONCLUIDA)
        .order_by("-fecha_fin_atencion", "-id")
    )
    if zona_obj is not None:
        turnos_qs = turnos_qs.filter(zona=zona_obj)

    duraciones_globales = []
    agrupado = {}
    detalle_atenciones = []

    for turno in turnos_qs:
        duracion = turno.duracion_atencion_segundos_calculada
        if duracion is not None:
            duraciones_globales.append(duracion)

        es_otro = bool(turno.tramite and getattr(turno.tramite, "es_otro", False))
        nombre_tramite = turno.nombre_tramite_efectivo
        clave = (turno.zona_id, turno.zona.codigo, turno.zona.nombre, nombre_tramite, es_otro)

        if clave not in agrupado:
            agrupado[clave] = {
                "zona_id": turno.zona_id,
                "zona_codigo": turno.zona.codigo,
                "zona_nombre": turno.zona.nombre,
                "tramite_nombre": nombre_tramite,
                "es_otro": es_otro,
                "cantidad_realizada": 0,
                "duraciones": [],
            }

        agrupado[clave]["cantidad_realizada"] += 1
        if duracion is not None:
            agrupado[clave]["duraciones"].append(duracion)

        if len(detalle_atenciones) < 150:
            funcionario_nombre = "-"
            if turno.funcionario_asignado:
                nombre_full = turno.funcionario_asignado.get_full_name().strip()
                funcionario_nombre = nombre_full or turno.funcionario_asignado.username

            detalle_atenciones.append({
                "id": turno.id,
                "folio": turno.folio,
                "zona_codigo": turno.zona.codigo,
                "zona_nombre": turno.zona.nombre,
                "tramite_nombre": nombre_tramite,
                "es_otro": es_otro,
                "ventanilla_nombre": turno.ventanilla.nombre if turno.ventanilla else "-",
                "funcionario_nombre": funcionario_nombre,
                "nombre_ciudadano": turno.nombre_ciudadano,
                "rfc_ciudadano": turno.rfc_ciudadano,
                "telefono_ciudadano": turno.telefono_ciudadano,
                "correo_ciudadano": turno.correo_ciudadano,
                "fecha_asignacion": turno.fecha_asignacion.isoformat() if turno.fecha_asignacion else None,
                "fecha_fin_atencion": turno.fecha_fin_atencion.isoformat() if turno.fecha_fin_atencion else None,
                "duracion_segundos": duracion,
                "duracion_legible": _formatear_segundos(duracion),
            })

    estadisticas_tramites = []
    for item in sorted(
        agrupado.values(),
        key=lambda x: (x["zona_nombre"], -x["cantidad_realizada"], x["tramite_nombre"]),
    ):
        durs = item["duraciones"]
        prom = round(sum(durs) / len(durs), 1) if durs else None
        estadisticas_tramites.append({
            "zona_id": item["zona_id"],
            "zona_codigo": item["zona_codigo"],
            "zona_nombre": item["zona_nombre"],
            "tramite_nombre": item["tramite_nombre"],
            "es_otro": item["es_otro"],
            "cantidad_realizada": item["cantidad_realizada"],
            "tiempo_promedio_segundos": prom,
            "tiempo_promedio_legible": _formatear_segundos(prom),
            "tiempo_minimo_segundos": min(durs) if durs else None,
            "tiempo_maximo_segundos": max(durs) if durs else None,
        })

    prom_global = (
        round(sum(duraciones_globales) / len(duraciones_globales), 1)
        if duraciones_globales
        else None
    )

    return {
        "zona_filtrada": (
            {
                "id": zona_obj.id,
                "codigo": zona_obj.codigo,
                "nombre": zona_obj.nombre,
            }
            if zona_obj
            else None
        ),
        "zonas_disponibles": [
            {"id": z.id, "codigo": z.codigo, "nombre": z.nombre}
            for z in zonas_qs
        ],
        "resumen_general": {
            "total_atenciones": turnos_qs.count(),
            "atenciones_con_medicion": len(duraciones_globales),
            "tiempo_promedio_segundos": prom_global,
            "tiempo_promedio_legible": _formatear_segundos(prom_global),
            "tiempo_minimo_segundos": min(duraciones_globales) if duraciones_globales else None,
            "tiempo_minimo_legible": _formatear_segundos(min(duraciones_globales)) if duraciones_globales else "N/D",
            "tiempo_maximo_segundos": max(duraciones_globales) if duraciones_globales else None,
            "tiempo_maximo_legible": _formatear_segundos(max(duraciones_globales)) if duraciones_globales else "N/D",
        },
        "estadisticas_tramites": estadisticas_tramites,
        "detalle_atenciones": detalle_atenciones,
    }


def generar_excel_tramites_jefes(zona_id=None):
    datos = obtener_indicadores_jefes(zona_id=zona_id)
    if datos is None:
        raise ValueError("La zona especificada no existe.")

    wb = Workbook()
    ws = wb.active
    ws.title = "Trámites por Zona"

    fill_guinda = PatternFill("solid", fgColor="611232")
    fill_verde = PatternFill("solid", fgColor="002F2A")
    fill_sub = PatternFill("solid", fgColor="F3F5F8")
    fill_total = PatternFill("solid", fgColor="FBF6EA")

    font_banner = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
    font_meta = Font(name="Calibri", size=10, italic=True, color="52606D")
    font_header = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    font_data = Font(name="Calibri", size=10, color="161A1D")
    font_bold = Font(name="Calibri", size=10, bold=True, color="161A1D")

    thin_side = Side(style="thin", color="D9E2EC")
    border_cell = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    zona_info = datos["zona_filtrada"]
    alcance = (
        f"Zona: {zona_info['codigo']} - {zona_info['nombre']}"
        if zona_info
        else "Reporte General — Todas las Zonas"
    )

    ws.merge_cells("A1:F1")
    ws["A1"] = "SISTEMA INSTITUCIONAL DE GESTIÓN DE TURNOS — REPORTE DE TRÁMITES"
    ws["A1"].fill = fill_guinda
    ws["A1"].font = font_banner
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 30

    ws.merge_cells("A2:F2")
    ws["A2"] = f"{alcance} | Generado el {timezone.localtime().strftime('%d/%m/%Y %H:%M')}"
    ws["A2"].font = font_meta
    ws["A2"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[2].height = 20

    headers = [
        "Código Zona",
        "Zona de Atención",
        "Tipo de Trámite",
        "Clasificación",
        "Cantidad Realizada",
        "Tiempo Promedio de Atención",
    ]
    ws.row_dimensions[4].height = 24
    for col_idx, titulo in enumerate(headers, start=1):
        celda = ws.cell(row=4, column=col_idx, value=titulo)
        celda.fill = fill_verde
        celda.font = font_header
        celda.alignment = Alignment(
            horizontal="center" if col_idx in (1, 4, 5, 6) else "left",
            vertical="center",
        )
        celda.border = border_cell

    fila_inicio = 5
    fila_actual = fila_inicio
    for idx, row in enumerate(datos["estadisticas_tramites"]):
        valores = [
            row["zona_codigo"],
            row["zona_nombre"],
            row["tramite_nombre"],
            "Otro (Especificado)" if row["es_otro"] else "Catálogo",
            row["cantidad_realizada"],
            row["tiempo_promedio_legible"],
        ]
        for col_idx, val in enumerate(valores, start=1):
            c = ws.cell(row=fila_actual, column=col_idx, value=val)
            c.font = font_data
            c.border = border_cell
            if idx % 2 == 1:
                c.fill = fill_sub
            c.alignment = Alignment(
                horizontal="center" if col_idx in (1, 4, 5, 6) else "left",
                vertical="center",
            )
            if col_idx == 5:
                c.number_format = "#,##0"
        fila_actual += 1

    if fila_actual > fila_inicio:
        ws.cell(row=fila_actual, column=1, value="TOTAL GENERAL").font = font_bold
        ws.merge_cells(start_row=fila_actual, start_column=1, end_row=fila_actual, end_column=4)
        total_cell = ws.cell(
            row=fila_actual,
            column=5,
            value=f"=SUM(E{fila_inicio}:E{fila_actual - 1})",
        )
        total_cell.font = font_bold
        total_cell.number_format = "#,##0"
        total_cell.alignment = Alignment(horizontal="center", vertical="center")
        prom_cell = ws.cell(
            row=fila_actual,
            column=6,
            value=datos["resumen_general"]["tiempo_promedio_legible"],
        )
        prom_cell.font = font_bold
        prom_cell.alignment = Alignment(horizontal="center", vertical="center")
        for col_idx in range(1, 7):
            cell_t = ws.cell(row=fila_actual, column=col_idx)
            cell_t.fill = fill_total
            cell_t.border = border_cell
    else:
        ws.merge_cells("A5:F5")
        ws["A5"] = "No se registran trámites concluidos para el filtro seleccionado."
        ws["A5"].font = font_meta
        ws["A5"].alignment = Alignment(horizontal="center", vertical="center")

    ws_det = wb.create_sheet(title="Detalle de Atenciones")
    det_headers = [
        "Folio",
        "Zona",
        "Trámite Realizado",
        "Origen",
        "Ciudadano",
        "RFC",
        "Teléfono",
        "Correo Electrónico",
        "Ventanilla",
        "Asignación Ventanilla",
        "Fin Atención",
        "Duración (seg)",
        "Duración",
    ]
    for col_idx, titulo in enumerate(det_headers, start=1):
        c = ws_det.cell(row=1, column=col_idx, value=titulo)
        c.fill = fill_guinda
        c.font = font_header
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border_cell

    for row_idx, item in enumerate(datos["detalle_atenciones"], start=2):
        vals = [
            item["folio"],
            f"{item['zona_codigo']} - {item['zona_nombre']}",
            item["tramite_nombre"],
            "Otro" if item["es_otro"] else "Catálogo",
            item["nombre_ciudadano"],
            item["rfc_ciudadano"],
            item["telefono_ciudadano"] or "-",
            item["correo_ciudadano"] or "-",
            item["ventanilla_nombre"],
            item["fecha_asignacion"] or "-",
            item["fecha_fin_atencion"] or "-",
            item["duracion_segundos"] if item["duracion_segundos"] is not None else "-",
            item["duracion_legible"],
        ]
        for col_idx, val in enumerate(vals, start=1):
            c = ws_det.cell(row=row_idx, column=col_idx, value=val)
            c.font = font_data
            c.border = border_cell

    for hoja in (ws, ws_det):
        for col in hoja.columns:
            col_letter = get_column_letter(col[0].column)
            max_len = 14
            for cell in col:
                if cell.row <= 2 and hoja == ws:
                    continue
                val_str = str(cell.value or "")
                if not val_str.startswith("="):
                    max_len = max(max_len, min(len(val_str) + 4, 48))
            hoja.column_dimensions[col_letter].width = max_len

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    sufijo = f"zona_{zona_info['codigo'].lower()}" if zona_info else "general"
    nombre_archivo = f"reporte_tramites_{sufijo}_{timezone.localtime().strftime('%Y%m%d')}.xlsx"
    return buffer, nombre_archivo
