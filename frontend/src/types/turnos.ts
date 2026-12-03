
export type EstadoTurno =
  | 'PENDIENTE'
  | 'ASIGNADO'
  | 'ATENDIENDO'
  | 'ESPERANDO_ENCUESTA'
  | 'CERRADO'
  | 'CANCELADO';

export type EstadoOperativoManual =
  | 'DISPONIBLE'
  | 'PAUSADO'
  | 'FUERA_DE_SERVICIO';

export type EstadoOperativoPanel = EstadoOperativoManual | 'ATENDIENDO';

export interface Zona {
  id: number;
  codigo: string;
  nombre: string;
  estado_operativo: boolean;
}

export interface Requisito {
  id: number;
  descripcion: string;
  obligatorio: boolean;
}

export interface Tramite {
  id: number;
  nombre: string;
  requisitos: Requisito[];
  es_otro?: boolean;
}

export interface SolicitudTurnoPayload {
  zona: number;
  tramite: number | null;
  tramite_personalizado?: string;
  rfc_ciudadano: string;
  nombre_ciudadano: string;
  telefono_ciudadano: string;
  correo_ciudadano: string;
  confirmacion_requisitos: boolean;
}

export interface TurnoCreado {
  id: number;
  folio: string;
  zona: number;
  tramite: number | null;
  estado: EstadoTurno;
  rfc_ciudadano: string;
  nombre_ciudadano: string;
  fecha_creacion: string;
  fecha_inicio_atencion: string | null;
  fecha_fin_atencion: string | null;
  ventanilla_nombre: string | null;
}

export interface TurnoEstadoPublico {
  id: number;
  folio: string;
  estado: EstadoTurno;
  zona_codigo: string;
  zona_nombre: string;
  tramite_nombre: string | null;
  fecha_creacion: string;
  ventanilla_nombre: string | null;
}

export interface TurnoPanel {
  id: number;
  folio: string;
  zona: number;
  zona_codigo: string;
  zona_nombre: string;
  tramite: number | null;
  tramite_nombre: string | null;
  requisitos_declarados: Requisito[];
  rfc_ciudadano: string;
  nombre_ciudadano: string;
  estado: EstadoTurno;
  fecha_creacion: string;
  fecha_inicio_atencion: string | null;
  fecha_fin_atencion: string | null;
  ventanilla_nombre: string | null;
}

export interface Ventanilla {
  id: number;
  zona: number;
  zona_codigo: string;
  zona_nombre: string;
  nombre: string;
  activa: boolean;
  ocupada: boolean;
  funcionario_username: string | null;
}

export interface TurnoPantalla {
  id: number;
  folio: string;
  zona_codigo: string;
  zona_nombre: string;
  tramite_nombre: string | null;
  estado: EstadoTurno;
  ventanilla_nombre: string | null;
  fecha_creacion: string;
}

export interface PantallaTurnosData {
  en_atencion: TurnoPantalla[];
  proximos_turnos: TurnoPantalla[];
  en_espera: TurnoPantalla[];
}

export interface PanelFuncionarioData {
  funcionario: {
    id: number;
    username: string;
    nombre_completo: string;
  };
  estado_operativo: EstadoOperativoPanel;
  zonas_autorizadas: Zona[];
  turno_activo: TurnoPanel | null;
  historial_reciente: TurnoPanel[];
  ventanilla_actual: Ventanilla | null;
  ventanillas_disponibles: Ventanilla[];
  turnos_esperando_encuesta: TurnoPanel[];
}

export interface ResultadoAsignacion {
  mensaje?: string;
  folio?: string;
  error?: string;
}

export interface EstadisticaTramiteJefe {
  zona_id: number;
  zona_codigo: string;
  zona_nombre: string;
  tramite_nombre: string;
  es_otro: boolean;
  cantidad_realizada: number;
  tiempo_promedio_segundos: number | null;
  tiempo_promedio_legible: string;
  tiempo_minimo_segundos: number | null;
  tiempo_maximo_segundos: number | null;
}

export interface DetalleAtencionJefe {
  id: number;
  folio: string;
  zona_codigo: string;
  zona_nombre: string;
  tramite_nombre: string;
  es_otro: boolean;
  ventanilla_nombre: string;
  funcionario_nombre: string;
  nombre_ciudadano: string;
  rfc_ciudadano: string;
  telefono_ciudadano: string;
  correo_ciudadano: string;
  fecha_asignacion: string | null;
  fecha_fin_atencion: string | null;
  duracion_segundos: number | null;
  duracion_legible: string;
}

export interface IndicadoresJefesData {
  jefe: {
    username: string;
    nombre_completo: string;
  };
  zona_filtrada: {
    id: number;
    codigo: string;
    nombre: string;
  } | null;
  zonas_disponibles: {
    id: number;
    codigo: string;
    nombre: string;
  }[];
  resumen_general: {
    total_atenciones: number;
    atenciones_con_medicion: number;
    tiempo_promedio_segundos: number | null;
    tiempo_promedio_legible: string;
    tiempo_minimo_segundos: number | null;
    tiempo_minimo_legible: string;
    tiempo_maximo_segundos: number | null;
    tiempo_maximo_legible: string;
  };
  estadisticas_tramites: EstadisticaTramiteJefe[];
  detalle_atenciones: DetalleAtencionJefe[];
}
