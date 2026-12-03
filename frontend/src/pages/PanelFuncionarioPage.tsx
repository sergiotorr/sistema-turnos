import { useCallback, useEffect, useState } from 'react';
import {
  ApiError,
  asignarSiguienteTurno,
  cambiarEstadoFuncionario,
  finalizarAtencion,
  iniciarAtencion,
  loginFuncionario,
  logoutFuncionario,
  obtenerMiPanel,
  ocuparVentanilla,
  omitirEncuesta,
} from '../services/api';
import type {
  EstadoOperativoManual,
  PanelFuncionarioData,
} from '../types/turnos';

export function PanelFuncionarioPage() {
  const [autenticado, setAutenticado] = useState<boolean | null>(null);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');

  const [panel, setPanel] = useState<PanelFuncionarioData | null>(null);
  const [ventanillaSeleccionadaId, setVentanillaSeleccionadaId] = useState<
    number | ''
  >('');
  const [zonaSeleccionadaId, setZonaSeleccionadaId] = useState<number | ''>('');

  const [procesando, setProcesando] = useState(false);
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const cargarPanel = useCallback(async (silencioso = false) => {
    try {
      const datos = await obtenerMiPanel();
      setPanel(datos);
      setAutenticado(true);

      setVentanillaSeleccionadaId((prev) => {
        if (datos.ventanilla_actual) {
          return datos.ventanilla_actual.id;
        }
        if (
          prev !== '' &&
          datos.ventanillas_disponibles.some((v) => v.id === prev)
        ) {
          return prev;
        }
        return datos.ventanillas_disponibles.length > 0
          ? datos.ventanillas_disponibles[0].id
          : '';
      });

      setZonaSeleccionadaId((prev) => {
        if (
          prev !== '' &&
          datos.zonas_autorizadas.some((z) => z.id === prev)
        ) {
          return prev;
        }
        return datos.zonas_autorizadas.length > 0
          ? datos.zonas_autorizadas[0].id
          : '';
      });
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        setAutenticado(false);
        setPanel(null);
      } else if (!silencioso) {
        setError(
          err instanceof Error
            ? err.message
            : 'No se pudo actualizar el panel.'
        );
      }
    }
  }, []);

  useEffect(() => {
    cargarPanel();
  }, [cargarPanel]);

  // Actualización periódica cada 3 segundos para recibir asignaciones dinámicas
  useEffect(() => {
    if (autenticado !== true) return;

    const intervalo = window.setInterval(() => {
      cargarPanel(true);
    }, 3000);

    return () => window.clearInterval(intervalo);
  }, [autenticado, cargarPanel]);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    if (procesando) return;

    setProcesando(true);
    setError(null);
    setMensaje(null);

    try {
      await loginFuncionario(username, password);
      setPassword('');
      await cargarPanel();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Error al iniciar sesión.'
      );
    } finally {
      setProcesando(false);
    }
  }

  async function handleLogout() {
    setProcesando(true);
    setError(null);
    setMensaje(null);
    try {
      await logoutFuncionario();
      setAutenticado(false);
      setPanel(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Error al cerrar sesión.');
    } finally {
      setProcesando(false);
    }
  }

  async function ejecutarAccion(accion: () => Promise<{ mensaje?: string }>) {
    if (procesando) return;
    setProcesando(true);
    setError(null);
    setMensaje(null);

    try {
      const res = await accion();
      if (res?.mensaje) {
        setMensaje(res.mensaje);
      }
      await cargarPanel();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'No se pudo completar la acción.'
      );
      await cargarPanel(true);
    } finally {
      setProcesando(false);
    }
  }

  if (autenticado === null) {
    return (
      <div className="card">
        <p>Verificando sesión de funcionario...</p>
      </div>
    );
  }

  if (!autenticado || !panel) {
    return (
      <div className="card" style={{ maxWidth: '460px', margin: '0 auto' }}>
        <h1 className="card-title">Acceso para funcionarios</h1>
        <p className="card-subtitle">
          Inicie sesión con su cuenta institucional asignada al grupo
          Funcionarios.
        </p>

        {error && <div className="alert alert-error">{error}</div>}

        <form onSubmit={handleLogin}>
          <div className="form-group">
            <label className="form-label" htmlFor="username">
              Usuario
            </label>
            <input
              id="username"
              type="text"
              className="form-input"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
            />
          </div>

          <div className="form-group">
            <label className="form-label" htmlFor="password">
              Contraseña
            </label>
            <input
              id="password"
              type="password"
              className="form-input"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>

          <button
            type="submit"
            className="btn btn-primary"
            style={{ width: '100%' }}
            disabled={procesando}
          >
            {procesando ? 'Ingresando...' : 'Iniciar sesión'}
          </button>
        </form>
      </div>
    );
  }

  const turno = panel.turno_activo;

  return (
    <div>
      {error && <div className="alert alert-error">{error}</div>}
      {mensaje && <div className="alert alert-info">{mensaje}</div>}

      {/* Encabezado de identidad, ventanilla y estado operativo */}
      <div className="card">
        <div className="panel-header">
          <div>
            <h1 className="card-title">{panel.funcionario.nombre_completo}</h1>
            <p className="card-subtitle" style={{ marginBottom: 0 }}>
              Usuario: <strong>{panel.funcionario.username}</strong> — Estado:{' '}
              <span
                className={`badge badge-${panel.estado_operativo.toLowerCase()}`}
              >
                {panel.estado_operativo}
              </span>
              {panel.ventanilla_actual && (
                <>
                  {' '}
                  — Ventanilla activa:{' '}
                  <strong>
                    {panel.ventanilla_actual.nombre} (
                    {panel.ventanilla_actual.zona_nombre})
                  </strong>
                </>
              )}
            </p>
          </div>

          <div className="btn-row" style={{ marginTop: 0 }}>
            <select
              aria-label="Estado operativo"
              className="form-select"
              style={{ width: 'auto' }}
              disabled={procesando || turno !== null}
              value={
                panel.estado_operativo === 'ATENDIENDO'
                  ? 'DISPONIBLE'
                  : panel.estado_operativo
              }
              onChange={(e) =>
                ejecutarAccion(() =>
                  cambiarEstadoFuncionario(
                    e.target.value as EstadoOperativoManual
                  )
                )
              }
            >
              <option value="DISPONIBLE">Disponible</option>
              <option value="PAUSADO">Pausado</option>
              <option value="FUERA_DE_SERVICIO">Fuera de servicio</option>
            </select>

            <button
              type="button"
              className="btn btn-secondary"
              disabled={procesando}
              onClick={handleLogout}
            >
              Cerrar sesión
            </button>
          </div>
        </div>
      </div>

      {/* Configuración de ventanilla física */}
      <div className="card">
        <h2 className="card-title">Ventanilla de atención</h2>
        {panel.ventanillas_disponibles.length === 0 ? (
          <div className="alert alert-warning" style={{ marginBottom: 0 }}>
            No hay ventanillas libres disponibles en sus zonas autorizadas en
            este momento.
          </div>
        ) : (
          <div>
            <p className="card-subtitle">
              {panel.ventanilla_actual
                ? 'Su ventanilla recibe turnos automáticamente mientras su estado sea Disponible.'
                : 'Seleccione una ventanilla libre de su zona para comenzar a recibir turnos automáticamente.'}
            </p>

            <div className="btn-row">
              <select
                aria-label="Seleccionar ventanilla"
                className="form-select"
                style={{ maxWidth: '340px' }}
                disabled={procesando || turno !== null}
                value={ventanillaSeleccionadaId}
                onChange={(e) =>
                  setVentanillaSeleccionadaId(Number(e.target.value))
                }
              >
                {panel.ventanillas_disponibles.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.nombre} — {v.zona_codigo} ({v.zona_nombre})
                  </option>
                ))}
              </select>

              <button
                type="button"
                className="btn btn-primary"
                disabled={
                  procesando ||
                  turno !== null ||
                  ventanillaSeleccionadaId === '' ||
                  panel.ventanilla_actual?.id === ventanillaSeleccionadaId
                }
                onClick={() =>
                  ejecutarAccion(() =>
                    ocuparVentanilla(Number(ventanillaSeleccionadaId))
                  )
                }
              >
                {panel.ventanilla_actual
                  ? 'Cambiar ventanilla'
                  : 'Abrir ventanilla'}
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Módulo de turno activo */}
      <div className="card">
        <h2 className="card-title">Gestión de atención</h2>

        {!turno ? (
          <div>
            <p className="card-subtitle">
              {panel.ventanilla_actual &&
              panel.estado_operativo === 'DISPONIBLE'
                ? 'Ventanilla lista y en espera de asignación automática de ciudadanos.'
                : 'Actualmente no tiene un turno asignado.'}
            </p>

            {panel.zonas_autorizadas.length > 0 && (
              <div className="btn-row">
                <select
                  aria-label="Zona de atención"
                  className="form-select"
                  style={{ maxWidth: '300px' }}
                  value={zonaSeleccionadaId}
                  onChange={(e) =>
                    setZonaSeleccionadaId(Number(e.target.value))
                  }
                >
                  {panel.zonas_autorizadas.map((z) => (
                    <option key={z.id} value={z.id}>
                      {z.codigo} - {z.nombre}
                    </option>
                  ))}
                </select>

                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={
                    procesando ||
                    zonaSeleccionadaId === '' ||
                    panel.estado_operativo !== 'DISPONIBLE'
                  }
                  onClick={() =>
                    ejecutarAccion(() =>
                      asignarSiguienteTurno(Number(zonaSeleccionadaId))
                    )
                  }
                >
                  {procesando
                    ? 'Consultando fila...'
                    : 'Solicitar siguiente turno manualmente'}
                </button>
              </div>
            )}
          </div>
        ) : (
          <div>
            <div className="folio-box">
              <div className="folio-label">
                Turno asignado a{' '}
                {turno.ventanilla_nombre ||
                  panel.ventanilla_actual?.nombre ||
                  'Ventanilla'}
              </div>
              <div className="folio-value">{turno.folio}</div>
              <span className={`badge badge-${turno.estado.toLowerCase()}`}>
                {turno.estado}
              </span>
            </div>

            <div className="detail-grid">
              <div className="detail-item">
                <div className="detail-label">Ciudadano</div>
                <div className="detail-value">{turno.nombre_ciudadano}</div>
              </div>
              <div className="detail-item">
                <div className="detail-label">RFC</div>
                <div className="detail-value">{turno.rfc_ciudadano}</div>
              </div>
              <div className="detail-item">
                <div className="detail-label">Zona</div>
                <div className="detail-value">
                  {turno.zona_codigo} - {turno.zona_nombre}
                </div>
              </div>
              <div className="detail-item">
                <div className="detail-label">Trámite</div>
                <div className="detail-value">
                  {turno.tramite_nombre || 'No especificado'}
                </div>
              </div>
            </div>

            {turno.requisitos_declarados.length > 0 && (
              <div style={{ marginTop: '1rem' }}>
                <strong>
                  Requisitos documentales declarados por el ciudadano:
                </strong>
                <ul>
                  {turno.requisitos_declarados.map((req) => (
                    <li key={req.id}>
                      {req.descripcion}{' '}
                      {req.obligatorio ? '(Obligatorio)' : '(Opcional)'}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="btn-row">
              {turno.estado === 'ASIGNADO' && (
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={procesando}
                  onClick={() =>
                    ejecutarAccion(() => iniciarAtencion(turno.id))
                  }
                >
                  Iniciar atención
                </button>
              )}

              {turno.estado === 'ATENDIENDO' && (
                <button
                  type="button"
                  className="btn btn-success"
                  disabled={procesando}
                  onClick={() =>
                    ejecutarAccion(() => finalizarAtencion(turno.id))
                  }
                >
                  Finalizar atención y liberar ventanilla
                </button>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Turnos concluidos pendientes de encuesta */}
      {panel.turnos_esperando_encuesta.length > 0 && (
        <div className="card">
          <h2 className="card-title">Turnos pendientes de encuesta</h2>
          <p className="card-subtitle">
            Su ventanilla ya quedó libre para atender nuevos ciudadanos. Si el
            ciudadano se retiró sin responder la encuesta, puede omitirla aquí:
          </p>
          <div className="table-wrapper">
            <table>
              <thead>
                <tr>
                  <th>Folio</th>
                  <th>Ciudadano</th>
                  <th>Trámite</th>
                  <th>Acción</th>
                </tr>
              </thead>
              <tbody>
                {panel.turnos_esperando_encuesta.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.folio}</strong>
                    </td>
                    <td>{item.nombre_ciudadano}</td>
                    <td>{item.tramite_nombre || '-'}</td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-danger"
                        style={{ padding: '0.35rem 0.75rem', fontSize: '0.85rem' }}
                        disabled={procesando}
                        onClick={() =>
                          ejecutarAccion(() => omitirEncuesta(item.id))
                        }
                      >
                        Omitir encuesta
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Historial reciente */}
      <div className="card">
        <h2 className="card-title">Atenciones cerradas recientes</h2>
        {panel.historial_reciente.length === 0 ? (
          <p className="card-subtitle" style={{ marginBottom: 0 }}>
            Aún no registra atenciones cerradas.
          </p>
        ) : (
          <div className="table-wrapper">
            <table>
              <thead>
                <tr>
                  <th>Folio</th>
                  <th>Zona</th>
                  <th>Trámite</th>
                  <th>Ciudadano</th>
                  <th>Estado</th>
                </tr>
              </thead>
              <tbody>
                {panel.historial_reciente.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.folio}</strong>
                    </td>
                    <td>{item.zona_nombre}</td>
                    <td>{item.tramite_nombre || '-'}</td>
                    <td>{item.nombre_ciudadano}</td>
                    <td>
                      <span className="badge badge-cerrado">{item.estado}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
