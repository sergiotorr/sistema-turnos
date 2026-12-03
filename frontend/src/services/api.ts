import type {
  EstadoOperativoManual,
  IndicadoresJefesData,
  PanelFuncionarioData,
  PantallaTurnosData,
  ResultadoAsignacion,
  SolicitudTurnoPayload,
  Tramite,
  TurnoCreado,
  TurnoEstadoPublico,
  Zona,
} from '../types/turnos';

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';

let csrfTokenCache: string | null = null;

export class ApiError extends Error {
  status: number;
  data: unknown;

  constructor(message: string, status: number, data: unknown) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

function leerCookie(nombre: string): string | null {
  const coincidencia = document.cookie
    .split('; ')
    .find((fila) => fila.startsWith(`${nombre}=`));

  return coincidencia
    ? decodeURIComponent(coincidencia.split('=')[1])
    : null;
}

async function obtenerCsrfToken(): Promise<string> {
  const desdeCookie = leerCookie('csrftoken');

  if (desdeCookie) {
    csrfTokenCache = desdeCookie;
    return desdeCookie;
  }

  if (csrfTokenCache) {
    return csrfTokenCache;
  }

  const respuesta = await fetch(`${API_BASE_URL}/api/auth/csrf/`, {
    method: 'GET',
    credentials: 'include',
  });

  const datos = await respuesta.json();
  csrfTokenCache = datos.csrfToken;

  return datos.csrfToken;
}

function extraerMensajeError(data: unknown, status: number): string {
  if (data && typeof data === 'object') {
    const obj = data as Record<string, unknown>;

    if (typeof obj.error === 'string') return obj.error;
    if (typeof obj.detail === 'string') return obj.detail;

    for (const valor of Object.values(obj)) {
      if (typeof valor === 'string') return valor;

      if (Array.isArray(valor) && typeof valor[0] === 'string') {
        return valor[0];
      }
    }
  }

  return `Error en la solicitud (HTTP ${status})`;
}

async function request<T>(
  endpoint: string,
  options: RequestInit = {}
): Promise<T> {
  const method = (options.method || 'GET').toUpperCase();

  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options.headers as Record<string, string>),
  };

  if (method !== 'GET' && method !== 'HEAD') {
    const token = await obtenerCsrfToken();
    headers['X-CSRFToken'] = token;
  }

  const respuesta = await fetch(`${API_BASE_URL}${endpoint}`, {
    ...options,
    method,
    headers,
    credentials: 'include',
  });

  const texto = await respuesta.text();

  let data: unknown = null;

  if (texto) {
    try {
      data = JSON.parse(texto);
    } catch {
      throw new ApiError(
        `El servidor devolvió una respuesta inesperada (HTTP ${respuesta.status}).`,
        respuesta.status,
        texto
      );
    }
  }

  if (!respuesta.ok) {
    throw new ApiError(
      extraerMensajeError(data, respuesta.status),
      respuesta.status,
      data
    );
  }

  return data as T;
}

// --- Endpoints Públicos (Portal Ciudadano) ---

export function listarZonas(): Promise<Zona[]> {
  return request<Zona[]>('/api/zonas/');
}

export function listarTramitesPorZona(zonaId: number): Promise<Tramite[]> {
  return request<Tramite[]>(`/api/zonas/${zonaId}/tramites/`);
}

export function generarTurno(
  payload: SolicitudTurnoPayload
): Promise<TurnoCreado> {
  return request<TurnoCreado>('/api/turnos/generar/', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function consultarEstadoTurno(
  turnoId: number
): Promise<TurnoEstadoPublico> {
  return request<TurnoEstadoPublico>(`/api/turnos/${turnoId}/estado/`);
}

export function registrarEncuesta(
  turnoId: number,
  respuestas_json: Record<string, unknown>
): Promise<{ mensaje: string }> {
  return request<{ mensaje: string }>(`/api/turnos/${turnoId}/encuesta/`, {
    method: 'POST',
    body: JSON.stringify({ respuestas_json }),
  });
}

// --- Monitor Público de Turnos ---

export function consultarPantallaTurnos(
  zona?: string
): Promise<PantallaTurnosData> {
  const query = zona ? `?zona=${encodeURIComponent(zona)}` : '';

  return request<PantallaTurnosData>(`/api/pantalla/turnos/${query}`);
}

// --- Endpoints Autenticados (Panel de Funcionarios) ---

export async function loginFuncionario(
  username: string,
  password: string
): Promise<{ mensaje: string; username: string }> {
  const res = await request<{ mensaje: string; username: string }>(
    '/api/auth/login/',
    {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }
  );

  csrfTokenCache = null;

  return res;
}

export async function logoutFuncionario(): Promise<{ mensaje: string }> {
  const res = await request<{ mensaje: string }>('/api/auth/logout/', {
    method: 'POST',
  });

  csrfTokenCache = null;

  return res;
}

export function obtenerMiPanel(): Promise<PanelFuncionarioData> {
  return request<PanelFuncionarioData>('/api/funcionarios/mi-panel/');
}

export function cambiarEstadoFuncionario(
  estado_operativo: EstadoOperativoManual
): Promise<{ mensaje: string; estado_operativo: EstadoOperativoManual }> {
  return request('/api/funcionarios/estado/', {
    method: 'POST',
    body: JSON.stringify({ estado_operativo }),
  });
}

export function asignarSiguienteTurno(
  zonaId: number
): Promise<ResultadoAsignacion> {
  return request<ResultadoAsignacion>(`/asignar/${zonaId}/`, {
    method: 'POST',
  });
}

// --- Gestión de Ventanillas ---

export function ocuparVentanilla(
  ventanillaId: number
): Promise<{ mensaje: string; ventanilla: string; folio?: string }> {
  return request(`/api/funcionarios/ventanillas/${ventanillaId}/ocupar/`, {
    method: 'POST',
  });
}

// --- Atención de Turnos ---

export function iniciarAtencion(
  turnoId: number
): Promise<{ mensaje: string; fecha_inicio_atencion: string }> {
  return request(`/api/turnos/${turnoId}/iniciar/`, {
    method: 'POST',
  });
}

export function finalizarAtencion(
  turnoId: number
): Promise<{ mensaje: string }> {
  return request(`/api/turnos/${turnoId}/finalizar/`, {
    method: 'POST',
  });
}

export function omitirEncuesta(
  turnoId: number
): Promise<{ mensaje: string }> {
  return request(`/api/turnos/${turnoId}/omitir-encuesta/`, {
    method: 'POST',
  });
}

// --- Entorno Independiente de Jefes (Indicadores y Reportes Excel) ---

export async function loginJefe(
  username: string,
  password: string
): Promise<{ mensaje: string; username: string; nombre_completo: string }> {
  const res = await request<{
    mensaje: string;
    username: string;
    nombre_completo: string;
  }>('/api/jefes/login/', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  });

  csrfTokenCache = null;

  return res;
}

export async function logoutJefe(): Promise<{ mensaje: string }> {
  const res = await request<{ mensaje: string }>('/api/jefes/logout/', {
    method: 'POST',
  });

  csrfTokenCache = null;

  return res;
}

export function obtenerIndicadoresJefes(
  zonaId?: number
): Promise<IndicadoresJefesData> {
  const query = zonaId !== undefined ? `?zona_id=${zonaId}` : '';

  return request<IndicadoresJefesData>(`/api/jefes/indicadores/${query}`);
}

export function obtenerUrlDescargaExcelJefes(zonaId?: number): string {
  const query = zonaId !== undefined ? `?zona_id=${zonaId}` : '';

  return `${API_BASE_URL}/api/jefes/reportes/excel/${query}`;
}
