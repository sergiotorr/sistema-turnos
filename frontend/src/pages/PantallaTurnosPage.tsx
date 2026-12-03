import { useCallback, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { consultarPantallaTurnos, listarZonas } from '../services/api';
import type { PantallaTurnosData, Zona } from '../types/turnos';

function reproducirTimbreLlamado() {
  try {
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext: typeof AudioContext })
        .webkitAudioContext;
    if (!AudioCtx) return;

    const ctx = new AudioCtx();
    const ahora = ctx.currentTime;

    // Primer tono (Mi5)
    const osc1 = ctx.createOscillator();
    const gain1 = ctx.createGain();
    osc1.type = 'sine';
    osc1.frequency.setValueAtTime(659.25, ahora);
    gain1.gain.setValueAtTime(0.18, ahora);
    gain1.gain.exponentialRampToValueAtTime(0.001, ahora + 0.35);
    osc1.connect(gain1);
    gain1.connect(ctx.destination);
    osc1.start(ahora);
    osc1.stop(ahora + 0.36);

    // Segundo tono (Do5)
    const osc2 = ctx.createOscillator();
    const gain2 = ctx.createGain();
    osc2.type = 'sine';
    osc2.frequency.setValueAtTime(523.25, ahora + 0.28);
    gain2.gain.setValueAtTime(0.22, ahora + 0.28);
    gain2.gain.exponentialRampToValueAtTime(0.001, ahora + 0.85);
    osc2.connect(gain2);
    gain2.connect(ctx.destination);
    osc2.start(ahora + 0.28);
    osc2.stop(ahora + 0.86);
  } catch {
    // El navegador bloquea audio si aún no hubo interacción del usuario
  }
}

export function PantallaTurnosPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const zonaFiltro = searchParams.get('zona') || '';

  const [zonas, setZonas] = useState<Zona[]>([]);
  const [datos, setDatos] = useState<PantallaTurnosData>({
    en_atencion: [],
    proximos_turnos: [],
    en_espera: [],
  });
  const [sonidoActivo, setSonidoActivo] = useState<boolean>(false);
  const [ahora, setAhora] = useState<Date>(() => new Date());
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const idsLlamadosPrevios = useRef<Set<number> | null>(null);

  // Reloj digital en tiempo real
  useEffect(() => {
    const timer = window.setInterval(() => {
      setAhora(new Date());
    }, 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    listarZonas()
      .then(setZonas)
      .catch(() => {});
  }, []);

  const cargarPantalla = useCallback(
    async (silencioso = false) => {
      if (!silencioso) setCargando(true);
      try {
        const respuesta = await consultarPantallaTurnos(
          zonaFiltro || undefined
        );

        const idsAsignadosActuales = new Set(
          respuesta.en_atencion
            .filter((t) => t.estado === 'ASIGNADO')
            .map((t) => t.id)
        );

        if (idsLlamadosPrevios.current !== null && sonidoActivo) {
          let hayNuevoLlamado = false;
          idsAsignadosActuales.forEach((id) => {
            if (!idsLlamadosPrevios.current?.has(id)) {
              hayNuevoLlamado = true;
            }
          });
          if (hayNuevoLlamado) {
            reproducirTimbreLlamado();
          }
        }
        idsLlamadosPrevios.current = idsAsignadosActuales;

        setDatos(respuesta);
        setError(null);
      } catch (err) {
        if (!silencioso) {
          setError(
            err instanceof Error
              ? err.message
              : 'No se pudo actualizar el monitor de turnos.'
          );
        }
      } finally {
        if (!silencioso) setCargando(false);
      }
    },
    [zonaFiltro, sonidoActivo]
  );

  useEffect(() => {
    cargarPantalla();
    const intervalo = window.setInterval(() => {
      cargarPantalla(true);
    }, 3000);

    return () => window.clearInterval(intervalo);
  }, [cargarPantalla]);

  function handleCambiarZona(codigoZona: string) {
    idsLlamadosPrevios.current = null;
    if (codigoZona) {
      setSearchParams({ zona: codigoZona });
    } else {
      setSearchParams({});
    }
  }

  function handleToggleSonido() {
    const nuevoEstado = !sonidoActivo;
    setSonidoActivo(nuevoEstado);
    if (nuevoEstado) {
      reproducirTimbreLlamado();
    }
  }

  const horaFormateada = ahora.toLocaleTimeString('es-MX', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });

  const fechaFormateada = ahora.toLocaleDateString('es-MX', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  });

  // Priorizamos un turno en estado ASIGNADO (Llamando) para el banner principal
  const turnoDestacado =
    datos.en_atencion.find((t) => t.estado === 'ASIGNADO') ||
    datos.en_atencion[0] ||
    null;

  return (
    <div className="monitor-shell">
      {/* Encabezado institucional tipo pantalla bancaria */}
      <header className="monitor-topbar">
        <div className="monitor-brand-group">
          <div className="monitor-emblem">ST</div>
          <div>
            <h1 className="monitor-title">
              Gestión de Turnos
            </h1>
            <p className="monitor-subtitle">
              Tablero de llamados y seguimiento en sala de espera
            </p>
          </div>
        </div>

        <div className="monitor-controls">
          <select
            aria-label="Filtrar por zona de atención"
            className="monitor-select"
            value={zonaFiltro}
            onChange={(e) => handleCambiarZona(e.target.value)}
          >
            <option value="">Todas las zonas de atención</option>
            {zonas.map((z) => (
              <option key={z.id} value={z.codigo}>
                {z.codigo} — {z.nombre}
              </option>
            ))}
          </select>

          <button
            type="button"
            className={`monitor-sound-btn ${sonidoActivo ? 'active' : ''}`}
            onClick={handleToggleSonido}
          >
            {sonidoActivo ? 'Timbre activado' : 'Activar timbre'}
          </button>

          <div className="monitor-clock-box">
            <div className="monitor-clock-time">{horaFormateada}</div>
            <div className="monitor-clock-date">{fechaFormateada}</div>
          </div>
        </div>
      </header>

      {/* Tablero principal de dos columnas */}
      <main className="monitor-board">
        {/* COLUMNA IZQUIERDA: TURNOS EN ATENCIÓN (CON VENTANILLA) */}
        <div>
          {error && <div className="alert alert-error">{error}</div>}

          <section className="monitor-section">
            <div className="monitor-section-header guinda">
              <h2 className="monitor-section-title">Turnos en atención</h2>
              <span className="monitor-count-pill">
                {datos.en_atencion.length} activo(s)
              </span>
            </div>

            <div className="monitor-section-body">
              {cargando ? (
                <div className="monitor-empty-state">
                  Sincronizando tablero de atención...
                </div>
              ) : datos.en_atencion.length === 0 ? (
                <div className="monitor-empty-state">
                  No hay turnos en atención en este momento. Por favor aguarde
                  su llamado en pantalla.
                </div>
              ) : (
                <>
                  {/* Tarjeta destacada del llamado más reciente */}
                  {turnoDestacado && (
                    <div className="monitor-hero-call">
                      <div>
                        <span className="monitor-hero-tag">
                          {turnoDestacado.estado === 'ASIGNADO'
                            ? 'Llamando ahora'
                            : 'Atención en curso'}
                        </span>
                        <div className="monitor-hero-folio">
                          {turnoDestacado.folio}
                        </div>
                        <div className="monitor-hero-zona">
                          Zona: {turnoDestacado.zona_nombre}
                        </div>
                      </div>

                      {turnoDestacado.ventanilla_nombre && (
                        <div className="monitor-hero-ventanilla">
                          <div className="monitor-hero-ventanilla-label">
                            Pasar a
                          </div>
                          <div className="monitor-hero-ventanilla-name">
                            {turnoDestacado.ventanilla_nombre}
                          </div>
                        </div>
                      )}
                    </div>
                  )}

                  {/* Cuadrícula de todas las ventanillas atendiendo */}
                  <div className="monitor-active-grid">
                    {datos.en_atencion.map((turno) => {
                      const esLlamado = turno.estado === 'ASIGNADO';
                      return (
                        <article
                          key={turno.id}
                          className={`monitor-active-card ${
                            esLlamado ? 'llamando' : ''
                          }`}
                        >
                          <div className="monitor-active-card-top">
                            <div className="monitor-active-meta">
                              <span className="monitor-zona-chip">
                                {turno.zona_nombre}
                              </span>
                              <span
                                className={`monitor-status-chip ${
                                  esLlamado ? 'llamando' : 'atendiendo'
                                }`}
                              >
                                {esLlamado ? 'Llamando' : 'En atención'}
                              </span>
                            </div>

                            <div className="monitor-active-folio">
                              {turno.folio}
                            </div>
                          </div>

                          {turno.ventanilla_nombre && (
                            <div className="monitor-active-ventanilla">
                              <span>Ventanilla</span>
                              <strong>{turno.ventanilla_nombre}</strong>
                            </div>
                          )}
                        </article>
                      );
                    })}
                  </div>
                </>
              )}
            </div>
          </section>
        </div>

        {/* COLUMNA DERECHA: PRÓXIMOS TURNOS Y COLA EN ESPERA (SIN VENTANILLA) */}
        <div>
          {/* 1. Próximos turnos */}
          <section className="monitor-section">
            <div className="monitor-section-header verde">
              <h2 className="monitor-section-title">Próximos turnos</h2>
              <span className="monitor-count-pill">
                {datos.proximos_turnos.length}
              </span>
            </div>

            <div className="monitor-section-body">
              {datos.proximos_turnos.length === 0 ? (
                <div className="monitor-empty-state">
                  Sin turnos próximos en fila.
                </div>
              ) : (
                <div className="monitor-next-list">
                  {datos.proximos_turnos.map((turno, idx) => (
                    <div key={turno.id} className="monitor-next-item">
                      <div className="monitor-next-left">
                        <div className="monitor-rank-badge">#{idx + 1}</div>
                        <div>
                          <div className="monitor-next-folio">
                            {turno.folio}
                          </div>
                          <div className="monitor-next-zona">
                            {turno.zona_nombre}
                          </div>
                        </div>
                      </div>
                      <span className="badge badge-pendiente">Siguiente</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>

          {/* 2. Turnos en espera */}
          <section className="monitor-section">
            <div className="monitor-section-header neutro">
              <h2 className="monitor-section-title">Turnos en espera</h2>
              <span className="monitor-count-pill">
                {datos.en_espera.length} en fila
              </span>
            </div>

            <div className="monitor-section-body">
              {datos.en_espera.length === 0 ? (
                <div className="monitor-empty-state">
                  No hay ciudadanos en espera.
                </div>
              ) : (
                <div className="monitor-queue-scroll">
                  {datos.en_espera.map((turno, idx) => (
                    <div key={turno.id} className="monitor-queue-row">
                      <div style={{ display: 'flex', alignItems: 'center' }}>
                        <span className="monitor-queue-pos">#{idx + 1}</span>
                        <span className="monitor-queue-folio">
                          {turno.folio}
                        </span>
                      </div>
                      <span className="monitor-queue-zona">
                        {turno.zona_nombre}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>
        </div>
      </main>

      {/* Pie institucional */}
      <footer className="monitor-footer">
        <div>
          <span className="monitor-live-dot" />
          Conexión en tiempo real activa — La ventanilla se asigna
          automáticamente al momento de su llamado.
        </div>
        <div>Conserve su comprobante digital hasta concluir su trámite</div>
      </footer>
    </div>
  );
}