import { useCallback, useEffect, useState } from 'react';
import {
  ApiError,
  loginJefe,
  logoutJefe,
  obtenerIndicadoresJefes,
  obtenerUrlDescargaExcelJefes,
} from '../services/api';
import type { IndicadoresJefesData } from '../types/turnos';

export function PanelJefesPage() {
  const [autenticado, setAutenticado] = useState<boolean | null>(null);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');

  const [zonaFiltroId, setZonaFiltroId] = useState<number | ''>('');
  const [datos, setDatos] = useState<IndicadoresJefesData | null>(null);
  const [tabActiva, setTabActiva] = useState<'TIEMPOS' | 'REPORTES'>('TIEMPOS');

  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const cargarIndicadores = useCallback(async (zonaId?: number) => {
    setCargando(true);
    setError(null);
    try {
      const resp = await obtenerIndicadoresJefes(zonaId);
      setDatos(resp);
      setAutenticado(true);
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        setAutenticado(false);
        setDatos(null);
      } else {
        setError(
          err instanceof Error
            ? err.message
            : 'No fue posible cargar los indicadores directivos.'
        );
      }
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => {
    cargarIndicadores(zonaFiltroId === '' ? undefined : zonaFiltroId);
  }, [cargarIndicadores, zonaFiltroId]);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    if (cargando) return;
    setCargando(true);
    setError(null);

    try {
      await loginJefe(username, password);
      setPassword('');
      await cargarIndicadores(zonaFiltroId === '' ? undefined : zonaFiltroId);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'No se pudo iniciar sesión en el entorno directivo.'
      );
      setCargando(false);
    }
  }

  async function handleLogout() {
    await logoutJefe().catch(() => {});
    setAutenticado(false);
    setDatos(null);
  }

  if (autenticado === null && cargando) {
    return (
      <div className="card">
        <p>Verificando credenciales directivas...</p>
      </div>
    );
  }

  if (!autenticado || !datos) {
    return (
      <div className="card" style={{ maxWidth: '460px', margin: '0 auto' }}>
        <h1 className="card-title">Entorno Directivo — Acceso Jefes</h1>
        <p className="card-subtitle">
          Inicie sesión con una cuenta institucional asignada al grupo{' '}
          <strong>Jefes</strong> para consultar tiempos de atención y reportes.
        </p>

        {error && <div className="alert alert-error">{error}</div>}

        <form onSubmit={handleLogin}>
          <div className="form-group">
            <label className="form-label" htmlFor="jefe-user">
              Usuario directivo
            </label>
            <input
              id="jefe-user"
              type="text"
              className="form-input"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
            />
          </div>

          <div className="form-group">
            <label className="form-label" htmlFor="jefe-pass">
              Contraseña
            </label>
            <input
              id="jefe-pass"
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
            disabled={cargando}
          >
            {cargando ? 'Validando acceso...' : 'Ingresar al entorno de Jefes'}
          </button>
        </form>
      </div>
    );
  }

  const resumen = datos.resumen_general;

  return (
    <div>
      {error && <div className="alert alert-error">{error}</div>}

      <div className="card">
        <div className="panel-header">
          <div>
            <h1 className="card-title">
              Panel Directivo de Indicadores y Reportes
            </h1>
            <p className="card-subtitle" style={{ marginBottom: 0 }}>
              Sesión: <strong>{datos.jefe.nombre_completo}</strong> —{' '}
              {datos.zona_filtrada
                ? `Vista filtrada: ${datos.zona_filtrada.codigo} (${datos.zona_filtrada.nombre})`
                : 'Vista general (Todas las zonas)'}
            </p>
          </div>

          <div className="btn-row" style={{ marginTop: 0 }}>
            <select
              aria-label="Filtrar indicadores por zona"
              className="form-select"
              style={{ width: 'auto', minWidth: '240px' }}
              value={zonaFiltroId}
              onChange={(e) =>
                setZonaFiltroId(
                  e.target.value === '' ? '' : Number(e.target.value)
                )
              }
            >
              <option value="">Vista general (Todas las zonas)</option>
              {datos.zonas_disponibles.map((z) => (
                <option key={z.id} value={z.id}>
                  {z.codigo} — {z.nombre}
                </option>
              ))}
            </select>

            <button
              type="button"
              className="btn btn-secondary"
              onClick={() =>
                cargarIndicadores(zonaFiltroId === '' ? undefined : zonaFiltroId)
              }
            >
              Actualizar
            </button>

            <button
              type="button"
              className="btn btn-secondary"
              onClick={handleLogout}
            >
              Cerrar sesión
            </button>
          </div>
        </div>

        <div className="detail-grid" style={{ marginTop: '1.25rem' }}>
          <div className="detail-item">
            <div className="detail-label">Atenciones concluidas</div>
            <div
              className="detail-value"
              style={{ fontSize: '1.4rem', color: 'var(--primary)' }}
            >
              {resumen.total_atenciones}
            </div>
          </div>

          <div className="detail-item">
            <div className="detail-label">Tiempo promedio de atención</div>
            <div
              className="detail-value"
              style={{ fontSize: '1.4rem', color: 'var(--verde-oscuro)' }}
            >
              {resumen.tiempo_promedio_legible}
            </div>
          </div>

          <div className="detail-item">
            <div className="detail-label">Tiempo mínimo registrado</div>
            <div className="detail-value" style={{ fontSize: '1.4rem' }}>
              {resumen.tiempo_minimo_legible}
            </div>
          </div>

          <div className="detail-item">
            <div className="detail-label">Tiempo máximo registrado</div>
            <div className="detail-value" style={{ fontSize: '1.4rem' }}>
              {resumen.tiempo_maximo_legible}
            </div>
          </div>
        </div>

        <div className="btn-row" style={{ marginTop: '1.25rem' }}>
          <button
            type="button"
            className={`btn ${
              tabActiva === 'TIEMPOS' ? 'btn-primary' : 'btn-secondary'
            }`}
            onClick={() => setTabActiva('TIEMPOS')}
          >
            Consulta de tiempos de atención
          </button>
          <button
            type="button"
            className={`btn ${
              tabActiva === 'REPORTES' ? 'btn-primary' : 'btn-secondary'
            }`}
            onClick={() => setTabActiva('REPORTES')}
          >
            Estadísticas y exportación Excel (.xlsx)
          </button>
        </div>
      </div>

      {tabActiva === 'TIEMPOS' && (
        <>
          <div className="card">
            <h2 className="card-title">
              Tiempos promedio por trámite (Asignación de ventanilla → Fin de
              atención)
            </h2>
            <p className="card-subtitle">
              Cálculo automático basado en la hora exacta de asignación de
              ventanilla y la hora de conclusión del trámite.
            </p>

            {datos.estadisticas_tramites.length === 0 ? (
              <div className="alert alert-info" style={{ marginBottom: 0 }}>
                Aún no hay atenciones concluidas para los criterios
                seleccionados.
              </div>
            ) : (
              <div className="table-wrapper">
                <table>
                  <thead>
                    <tr>
                      <th>Zona</th>
                      <th>Trámite</th>
                      <th>Atenciones</th>
                      <th>Tiempo promedio</th>
                    </tr>
                  </thead>
                  <tbody>
                    {datos.estadisticas_tramites.map((est, idx) => (
                      <tr key={`${est.zona_id}-${est.tramite_nombre}-${idx}`}>
                        <td>
                          <strong>{est.zona_codigo}</strong> — {est.zona_nombre}
                        </td>
                        <td>
                          {est.tramite_nombre}{' '}
                          {est.es_otro && (
                            <span className="badge badge-pendiente">Otro</span>
                          )}
                        </td>
                        <td>{est.cantidad_realizada}</td>
                        <td>
                          <strong>{est.tiempo_promedio_legible}</strong>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="card">
            <h2 className="card-title">Registro individual de atenciones</h2>
            <p className="card-subtitle">
              Detalle cronológico de cada atención concluida con datos del
              ciudadano y duración exacta.
            </p>

            {datos.detalle_atenciones.length === 0 ? (
              <div className="alert alert-info" style={{ marginBottom: 0 }}>
                No existen registros de atención para mostrar.
              </div>
            ) : (
              <div className="table-wrapper">
                <table>
                  <thead>
                    <tr>
                      <th>Folio</th>
                      <th>Zona</th>
                      <th>Trámite</th>
                      <th>Ciudadano / Contacto</th>
                      <th>Ventanilla</th>
                      <th>Asignación</th>
                      <th>Finalización</th>
                      <th>Duración</th>
                    </tr>
                  </thead>
                  <tbody>
                    {datos.detalle_atenciones.map((det) => (
                      <tr key={det.id}>
                        <td>
                          <strong>{det.folio}</strong>
                        </td>
                        <td>{det.zona_nombre}</td>
                        <td>
                          {det.tramite_nombre}{' '}
                          {det.es_otro && (
                            <span className="badge badge-pendiente">Otro</span>
                          )}
                        </td>
                        <td>
                          <div>{det.nombre_ciudadano}</div>
                          <small style={{ color: 'var(--text-secondary)' }}>
                            {det.rfc_ciudadano}
                            {det.telefono_ciudadano
                              ? ` · ${det.telefono_ciudadano}`
                              : ''}
                            {det.correo_ciudadano
                              ? ` · ${det.correo_ciudadano}`
                              : ''}
                          </small>
                        </td>
                        <td>{det.ventanilla_nombre}</td>
                        <td>
                          {det.fecha_asignacion
                            ? new Date(
                                det.fecha_asignacion
                              ).toLocaleTimeString('es-MX')
                            : 'N/D'}
                        </td>
                        <td>
                          {det.fecha_fin_atencion
                            ? new Date(
                                det.fecha_fin_atencion
                              ).toLocaleTimeString('es-MX')
                            : 'N/D'}
                        </td>
                        <td>
                          <span className="badge badge-disponible">
                            {det.duracion_legible}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}

      {tabActiva === 'REPORTES' && (
        <div className="card">
          <div className="panel-header">
            <div>
              <h2 className="card-title">
                Estadísticas de trámites realizados y exportación Excel (.xlsx)
              </h2>
              <p className="card-subtitle">
                Agrupado por zona y tipo de trámite, incluyendo los trámites
                registrados mediante «Otro» con su nombre específico.
              </p>
            </div>

            <div className="btn-row" style={{ marginTop: 0 }}>
              <a
                href={obtenerUrlDescargaExcelJefes()}
                className="btn btn-primary"
                style={{ textDecoration: 'none' }}
              >
                Exportar Excel General (.xlsx)
              </a>

              {zonaFiltroId !== '' && (
                <a
                  href={obtenerUrlDescargaExcelJefes(Number(zonaFiltroId))}
                  className="btn btn-success"
                  style={{ textDecoration: 'none' }}
                >
                  Exportar Excel de esta Zona (.xlsx)
                </a>
              )}
            </div>
          </div>

          {datos.estadisticas_tramites.length === 0 ? (
            <div className="alert alert-info" style={{ marginBottom: 0 }}>
              No hay trámites realizados registrados todavía.
            </div>
          ) : (
            <div className="table-wrapper">
              <table>
                <thead>
                  <tr>
                    <th>Código Zona</th>
                    <th>Zona</th>
                    <th>Tipo de Trámite</th>
                    <th>Origen</th>
                    <th>Cantidad de veces realizado</th>
                    <th>Tiempo promedio</th>
                  </tr>
                </thead>
                <tbody>
                  {datos.estadisticas_tramites.map((est, idx) => (
                    <tr key={`${est.zona_id}-${est.tramite_nombre}-${idx}`}>
                      <td>{est.zona_codigo}</td>
                      <td>{est.zona_nombre}</td>
                      <td>
                        <strong>{est.tramite_nombre}</strong>
                      </td>
                      <td>
                        {est.es_otro ? (
                          <span className="badge badge-pendiente">
                            Otro (Capturado)
                          </span>
                        ) : (
                          <span className="badge badge-asignado">Catálogo</span>
                        )}
                      </td>
                      <td>
                        <strong>{est.cantidad_realizada}</strong>
                      </td>
                      <td>{est.tiempo_promedio_legible}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
