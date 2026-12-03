
import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  ApiError,
  consultarEstadoTurno,
  generarTurno,
  listarTramitesPorZona,
  listarZonas,
  registrarEncuesta,
} from '../services/api';
import type {
  EstadoTurno,
  Tramite,
  TurnoEstadoPublico,
  Zona,
} from '../types/turnos';

type PasoPortal =
  | 'ZONA'
  | 'TRAMITE'
  | 'REQUISITOS'
  | 'REGISTRO'
  | 'SEGUIMIENTO';

const STORAGE_TURNO_ID = 'sistema_turnos_ciudadano_id';

const ETIQUETAS_ESTADO: Record<EstadoTurno, string> = {
  PENDIENTE: 'En fila de espera',
  ASIGNADO: 'Turno asignado — Pase a ventanilla',
  ATENDIENDO: 'En atención',
  ESPERANDO_ENCUESTA: 'Atención concluida — Encuesta pendiente',
  CERRADO: 'Turno finalizado',
  CANCELADO: 'Turno cancelado',
};

export function PortalCiudadanoPage() {
  const [searchParams] = useSearchParams();

  const [paso, setPaso] = useState<PasoPortal>('ZONA');
  const [zonas, setZonas] = useState<Zona[]>([]);
  const [zonaSeleccionada, setZonaSeleccionada] =
    useState<Zona | null>(null);

  const [tramites, setTramites] = useState<Tramite[]>([]);
  const [tramiteSeleccionado, setTramiteSeleccionado] =
    useState<Tramite | null>(null);

  const [tramitePersonalizado, setTramitePersonalizado] = useState('');

  const [requisitosMarcados, setRequisitosMarcados] = useState<
    Record<number, boolean>
  >({});

  // Datos del ciudadano
  const [rfc, setRfc] = useState('');
  const [nombreCompleto, setNombreCompleto] = useState('');
  const [telefono, setTelefono] = useState('');
  const [correo, setCorreo] = useState('');

  const [turnoActivo, setTurnoActivo] =
    useState<TurnoEstadoPublico | null>(null);

  // Estado de la encuesta
  const [calificacionGeneral, setCalificacionGeneral] =
    useState<number>(5);
  const [tiempoEspera, setTiempoEspera] = useState<number>(5);
  const [comentario, setComentario] = useState('');

  const [cargando, setCargando] = useState(true);
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Identificar si el trámite seleccionado corresponde a "Otro"
  const esTramiteOtro = Boolean(
    tramiteSeleccionado?.es_otro ||
      tramiteSeleccionado?.nombre.trim().toLowerCase() === 'otro'
  );

  // Cargar trámites correspondientes a una zona
  const seleccionarZona = useCallback(async (zona: Zona) => {
    setError(null);
    setCargando(true);

    setZonaSeleccionada(zona);
    setTramiteSeleccionado(null);
    setTramitePersonalizado('');

    try {
      const listaTramites = await listarTramitesPorZona(zona.id);

      setTramites(listaTramites);
      setPaso('TRAMITE');
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'No fue posible cargar los trámites de la zona.'
      );
    } finally {
      setCargando(false);
    }
  }, []);

  // Carga inicial: recuperar turno activo o procesar parámetro QR
  useEffect(() => {
    let cancelado = false;

    async function inicializar() {
      setCargando(true);
      setError(null);

      try {
        const turnoGuardadoId = localStorage.getItem(STORAGE_TURNO_ID);

        if (turnoGuardadoId) {
          try {
            const estadoTurno = await consultarEstadoTurno(
              Number(turnoGuardadoId)
            );

            if (!cancelado) {
              setTurnoActivo(estadoTurno);
              setPaso('SEGUIMIENTO');
              setCargando(false);
              return;
            }
          } catch {
            localStorage.removeItem(STORAGE_TURNO_ID);
          }
        }

        const listaZonas = await listarZonas();

        if (cancelado) return;

        setZonas(listaZonas);

        const paramZona = searchParams.get('zona');

        if (paramZona) {
          const coincidencia = listaZonas.find(
            (z) =>
              z.codigo.toLowerCase() === paramZona.trim().toLowerCase() ||
              String(z.id) === paramZona.trim()
          );

          if (coincidencia) {
            await seleccionarZona(coincidencia);
            return;
          }
        }
      } catch (err) {
        if (!cancelado) {
          setError(
            err instanceof Error
              ? err.message
              : 'No se pudo conectar con el servidor.'
          );
        }
      } finally {
        if (!cancelado) {
          setCargando(false);
        }
      }
    }

    inicializar();

    return () => {
      cancelado = true;
    };
  }, [searchParams, seleccionarZona]);

  // Actualización automática del estado del turno
  useEffect(() => {
    if (paso !== 'SEGUIMIENTO' || !turnoActivo) return;

    if (
      turnoActivo.estado === 'CERRADO' ||
      turnoActivo.estado === 'CANCELADO'
    ) {
      return;
    }

    const intervalo = window.setInterval(async () => {
      try {
        const actualizado = await consultarEstadoTurno(turnoActivo.id);
        setTurnoActivo(actualizado);
      } catch {
        // Ignorar fallos transitorios de red en polling
      }
    }, 3000);

    return () => window.clearInterval(intervalo);
  }, [paso, turnoActivo]);

  // Seleccionar un trámite
  function handleSeleccionarTramite(tramite: Tramite) {
    setError(null);
    setTramiteSeleccionado(tramite);

    const esOtro =
      Boolean(tramite.es_otro) ||
      tramite.nombre.trim().toLowerCase() === 'otro';

    if (esOtro) {
      // Permanecer en TRAMITE para capturar el nombre específico
      setTramitePersonalizado('');
      return;
    }

    setTramitePersonalizado('');

    const inicial: Record<number, boolean> = {};

    tramite.requisitos.forEach((req) => {
      inicial[req.id] = false;
    });

    setRequisitosMarcados(inicial);
    setPaso('REQUISITOS');
  }

  // Continuar después de especificar el trámite "Otro"
  function handleContinuarTramiteOtro(e: React.FormEvent) {
    e.preventDefault();

    if (!tramiteSeleccionado) return;

    const nombreLimpio = tramitePersonalizado.trim();

    if (nombreLimpio.length < 3) {
      setError(
        'Por favor escriba el nombre del trámite que necesita realizar (mínimo 3 caracteres).'
      );
      return;
    }

    setError(null);

    const inicial: Record<number, boolean> = {};

    tramiteSeleccionado.requisitos.forEach((req) => {
      inicial[req.id] = false;
    });

    setRequisitosMarcados(inicial);
    setPaso('REQUISITOS');
  }

  // Validación de requisitos obligatorios
  const requisitosObligatoriosPendientes = tramiteSeleccionado
    ? tramiteSeleccionado.requisitos.filter(
        (req) => req.obligatorio && !requisitosMarcados[req.id]
      )
    : [];

  function handleConfirmarRequisitos() {
    if (requisitosObligatoriosPendientes.length > 0) {
      setError(
        'Debe contar con todos los requisitos documentales obligatorios para solicitar un turno.'
      );
      return;
    }

    setError(null);
    setPaso('REGISTRO');
  }

  // Nombre del trámite que se mostrará en el portal
  const nombreTramiteActivo =
    esTramiteOtro && tramitePersonalizado.trim()
      ? tramitePersonalizado.trim().toUpperCase()
      : tramiteSeleccionado?.nombre || '';

  // Generar turno
  async function handleSolicitarTurno(e: React.FormEvent) {
    e.preventDefault();

    if (enviando || !zonaSeleccionada || !tramiteSeleccionado) return;

    const rfcLimpio = rfc.trim().toUpperCase();
    const nombreLimpio = nombreCompleto.trim().toUpperCase();
    const telefonoLimpio = telefono.replace(/\s+/g, '');
    const correoLimpio = correo.trim().toLowerCase();

    if (rfcLimpio.length < 12 || rfcLimpio.length > 13) {
      setError(
        'Ingrese un RFC válido de 12 o 13 caracteres (con homoclave).'
      );
      return;
    }

    if (nombreLimpio.length < 3) {
      setError('Ingrese su nombre completo.');
      return;
    }

    if (!/^\d{10}$/.test(telefonoLimpio)) {
      setError('Ingrese un número de teléfono válido a 10 dígitos.');
      return;
    }

    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(correoLimpio)) {
      setError('Ingrese un correo electrónico válido.');
      return;
    }

    if (esTramiteOtro && tramitePersonalizado.trim().length < 3) {
      setError('Especifique el nombre del trámite que desea realizar.');
      return;
    }

    setEnviando(true);
    setError(null);

    const nombreTramiteMostrar = esTramiteOtro
      ? tramitePersonalizado.trim().toUpperCase()
      : tramiteSeleccionado.nombre;

    try {
      const creado = await generarTurno({
        zona: zonaSeleccionada.id,
        tramite: tramiteSeleccionado.id,
        tramite_personalizado: esTramiteOtro
          ? tramitePersonalizado.trim().toUpperCase()
          : '',
        rfc_ciudadano: rfcLimpio,
        nombre_ciudadano: nombreLimpio,
        telefono_ciudadano: telefonoLimpio,
        correo_ciudadano: correoLimpio,
        confirmacion_requisitos: true,
      });

      localStorage.setItem(STORAGE_TURNO_ID, String(creado.id));

      setTurnoActivo({
        id: creado.id,
        folio: creado.folio,
        estado: creado.estado,
        zona_codigo: zonaSeleccionada.codigo,
        zona_nombre: zonaSeleccionada.nombre,
        tramite_nombre: nombreTramiteMostrar,
        ventanilla_nombre: creado.ventanilla_nombre ?? null,
        fecha_creacion: creado.fecha_creacion,
      });

      setPaso('SEGUIMIENTO');
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : 'No fue posible generar el turno. Intente nuevamente.'
      );
    } finally {
      setEnviando(false);
    }
  }

  // Registrar encuesta
  async function handleEnviarEncuesta(e: React.FormEvent) {
    e.preventDefault();

    if (enviando || !turnoActivo) return;

    setEnviando(true);
    setError(null);

    try {
      await registrarEncuesta(turnoActivo.id, {
        version: 'v1',
        calificacion_general: calificacionGeneral,
        tiempo_espera: tiempoEspera,
        comentario: comentario.trim(),
      });

      const actualizado = await consultarEstadoTurno(turnoActivo.id);
      setTurnoActivo(actualizado);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : 'No se pudo registrar la encuesta.'
      );
    } finally {
      setEnviando(false);
    }
  }

  // Reiniciar portal para solicitar otro turno
  function handleReiniciarPortal() {
    localStorage.removeItem(STORAGE_TURNO_ID);

    setTurnoActivo(null);
    setZonaSeleccionada(null);
    setTramiteSeleccionado(null);
    setTramitePersonalizado('');
    setRequisitosMarcados({});

    setRfc('');
    setNombreCompleto('');
    setTelefono('');
    setCorreo('');
    setComentario('');

    setError(null);
    setPaso('ZONA');

    listarZonas()
      .then(setZonas)
      .catch(() => {});
  }

  if (cargando) {
    return (
      <div className="card">
        <p>Cargando información del portal...</p>
      </div>
    );
  }

  const mostrarVentanilla =
    (turnoActivo?.estado === 'ASIGNADO' ||
      turnoActivo?.estado === 'ATENDIENDO') &&
    Boolean(turnoActivo?.ventanilla_nombre);

  return (
    <div>
      {error && <div className="alert alert-error">{error}</div>}

      {/* PASO 1: SELECCIÓN DE ZONA */}
      {paso === 'ZONA' && (
        <div className="card">
          <h1 className="card-title">
            1. Seleccione la zona de atención
          </h1>

          <p className="card-subtitle">
            Elija el área donde realizará su trámite institucional.
          </p>

          {zonas.length === 0 ? (
            <div className="alert alert-warning">
              No hay zonas operativas disponibles en este momento.
            </div>
          ) : (
            <div className="grid-options">
              {zonas.map((zona) => (
                <button
                  key={zona.id}
                  type="button"
                  className="option-btn"
                  onClick={() => seleccionarZona(zona)}
                >
                  <span className="option-code">{zona.codigo}</span>
                  <span className="option-name">{zona.nombre}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {/* PASO 2: SELECCIÓN DE TRÁMITE */}
      {paso === 'TRAMITE' && zonaSeleccionada && (
        <div className="card">
          <h1 className="card-title">
            2. Seleccione el trámite ({zonaSeleccionada.nombre})
          </h1>

          <p className="card-subtitle">
            Seleccione el servicio que desea gestionar en esta zona o elija{' '}
            <strong>Otro</strong> para especificar uno distinto.
          </p>

          {tramites.length === 0 ? (
            <div className="alert alert-warning">
              Esta zona no cuenta con trámites disponibles actualmente.
            </div>
          ) : (
            <div className="grid-options">
              {tramites.map((tramite) => {
                const esOtro =
                  Boolean(tramite.es_otro) ||
                  tramite.nombre.trim().toLowerCase() === 'otro';

                const seleccionado =
                  tramiteSeleccionado?.id === tramite.id;

                return (
                  <button
                    key={tramite.id}
                    type="button"
                    className="option-btn"
                    style={
                      seleccionado
                        ? {
                            borderColor: 'var(--primary)',
                            backgroundColor: '#fdf6f8',
                          }
                        : undefined
                    }
                    onClick={() => handleSeleccionarTramite(tramite)}
                  >
                    <span className="option-code">
                      {esOtro
                        ? 'Especificar trámite'
                        : `${tramite.requisitos.length} requisito(s)`}
                    </span>

                    <span className="option-name">
                      {tramite.nombre}
                    </span>
                  </button>
                );
              })}
            </div>
          )}

          {/* CAMPO DINÁMICO PARA OTRO TRÁMITE */}
          {esTramiteOtro && tramiteSeleccionado && (
            <form
              onSubmit={handleContinuarTramiteOtro}
              style={{
                marginTop: '1.25rem',
                padding: '1.15rem',
                backgroundColor: '#f8fafc',
                borderRadius: '8px',
                border: '1.5px solid var(--primary)',
              }}
            >
              <div
                className="form-group"
                style={{ marginBottom: '0.75rem' }}
              >
                <label
                  className="form-label"
                  htmlFor="tramite-personalizado"
                >
                  Nombre del trámite que necesita realizar en{' '}
                  <strong>{zonaSeleccionada.nombre}</strong>
                </label>

                <input
                  id="tramite-personalizado"
                  type="text"
                  className="form-input"
                  maxLength={200}
                  placeholder="Ej. Constancia de servicios, aclaración de pago, etc."
                  value={tramitePersonalizado}
                  onChange={(e) =>
                    setTramitePersonalizado(e.target.value)
                  }
                  autoFocus
                  required
                />
              </div>

              <button type="submit" className="btn btn-primary">
                Continuar con este trámite
              </button>
            </form>
          )}

          <div className="btn-row">
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => {
                setError(null);
                setTramiteSeleccionado(null);
                setTramitePersonalizado('');
                setPaso('ZONA');
              }}
            >
              Cambiar de zona
            </button>
          </div>
        </div>
      )}

      {/* PASO 3: REQUISITOS DOCUMENTALES */}
      {paso === 'REQUISITOS' &&
        zonaSeleccionada &&
        tramiteSeleccionado && (
          <div className="card">
            <h1 className="card-title">
              3. Validación de requisitos documentales
            </h1>

            <p className="card-subtitle">
              Trámite: <strong>{nombreTramiteActivo}</strong> — Zona:{' '}
              <strong>{zonaSeleccionada.nombre}</strong>
            </p>

            {tramiteSeleccionado.requisitos.length === 0 ? (
              <div className="alert alert-info">
                Este trámite no requiere documentación previa declarada.
              </div>
            ) : (
              <>
                <p>
                  Marque cada documento con el que cuenta físicamente en
                  este momento:
                </p>

                <ul className="req-list">
                  {tramiteSeleccionado.requisitos.map((req) => (
                    <li key={req.id}>
                      <label className="req-item">
                        <input
                          type="checkbox"
                          checked={Boolean(requisitosMarcados[req.id])}
                          onChange={(e) =>
                            setRequisitosMarcados((prev) => ({
                              ...prev,
                              [req.id]: e.target.checked,
                            }))
                          }
                        />

                        <span>
                          {req.descripcion}{' '}
                          {req.obligatorio && (
                            <strong>(Obligatorio)</strong>
                          )}
                        </span>
                      </label>
                    </li>
                  ))}
                </ul>

                {requisitosObligatoriosPendientes.length > 0 && (
                  <div className="alert alert-warning">
                    <strong>Documentación incompleta.</strong> Para
                    continuar, debe contar con:
                    <ul>
                      {requisitosObligatoriosPendientes.map((req) => (
                        <li key={req.id}>{req.descripcion}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </>
            )}

            <div className="btn-row">
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  setError(null);
                  setPaso('TRAMITE');
                }}
              >
                Regresar
              </button>

              <button
                type="button"
                className="btn btn-primary"
                disabled={requisitosObligatoriosPendientes.length > 0}
                onClick={handleConfirmarRequisitos}
              >
                Confirmo que cuento con los requisitos
              </button>
            </div>
          </div>
        )}

      {/* PASO 4: REGISTRO DEL CIUDADANO */}
      {paso === 'REGISTRO' &&
        zonaSeleccionada &&
        tramiteSeleccionado && (
          <div className="card">
            <h1 className="card-title">
              4. Registro del ciudadano
            </h1>

            <p className="card-subtitle">
              Complete sus datos para generar su folio de atención en{' '}
              <strong>{zonaSeleccionada.nombre}</strong> (Trámite:{' '}
              <strong>{nombreTramiteActivo}</strong>).
            </p>

            <form onSubmit={handleSolicitarTurno}>
              <div className="form-group">
                <label className="form-label" htmlFor="rfc">
                  RFC (con homoclave)
                </label>

                <input
                  id="rfc"
                  type="text"
                  className="form-input"
                  maxLength={13}
                  placeholder="Ej. XAXX010101000"
                  value={rfc}
                  onChange={(e) =>
                    setRfc(e.target.value.toUpperCase())
                  }
                  required
                />
              </div>

              <div className="form-group">
                <label className="form-label" htmlFor="nombre">
                  Nombre completo
                </label>

                <input
                  id="nombre"
                  type="text"
                  className="form-input"
                  maxLength={150}
                  placeholder="Nombre(s) y apellidos"
                  value={nombreCompleto}
                  onChange={(e) =>
                    setNombreCompleto(e.target.value)
                  }
                  required
                />
              </div>

              <div className="form-group">
                <label className="form-label" htmlFor="telefono">
                  Número de teléfono (10 dígitos)
                </label>

                <input
                  id="telefono"
                  type="tel"
                  className="form-input"
                  maxLength={15}
                  placeholder="Ej. 7711234567"
                  value={telefono}
                  onChange={(e) =>
                    setTelefono(e.target.value)
                  }
                  required
                />
              </div>

              <div className="form-group">
                <label className="form-label" htmlFor="correo">
                  Correo electrónico
                </label>

                <input
                  id="correo"
                  type="email"
                  className="form-input"
                  maxLength={150}
                  placeholder="correo@ejemplo.com"
                  value={correo}
                  onChange={(e) =>
                    setCorreo(e.target.value)
                  }
                  required
                />
              </div>

              <div className="btn-row">
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={enviando}
                  onClick={() => {
                    setError(null);
                    setPaso('REQUISITOS');
                  }}
                >
                  Regresar
                </button>

                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={enviando}
                >
                  {enviando
                    ? 'Generando turno...'
                    : 'Obtener turno'}
                </button>
              </div>
            </form>
          </div>
        )}

      {/* PASO 5: COMPROBANTE Y SEGUIMIENTO */}
      {paso === 'SEGUIMIENTO' && turnoActivo && (
        <div className="card">
          <h1 className="card-title">
            Comprobante y seguimiento de turno
          </h1>

          <p className="card-subtitle">
            Zona: <strong>{turnoActivo.zona_nombre}</strong>

            {turnoActivo.tramite_nombre && (
              <>
                {' '}
                — Trámite:{' '}
                <strong>{turnoActivo.tramite_nombre}</strong>
              </>
            )}
          </p>

          <div className="folio-box">
            <div className="folio-label">
              Su folio de atención es
            </div>

            <div className="folio-value">
              {turnoActivo.folio}
            </div>

            <span
              className={`badge badge-${turnoActivo.estado.toLowerCase()}`}
            >
              {ETIQUETAS_ESTADO[turnoActivo.estado]}
            </span>

            {mostrarVentanilla && (
              <div
                style={{
                  marginTop: '1rem',
                  padding: '0.75rem 1.25rem',
                  backgroundColor: '#1b4965',
                  color: '#ffffff',
                  borderRadius: '8px',
                  fontSize: '1.25rem',
                  fontWeight: 700,
                }}
              >
                Pase a: {turnoActivo.ventanilla_nombre}
              </div>
            )}
          </div>

          {turnoActivo.estado === 'PENDIENTE' && (
            <div className="alert alert-info">
              En fila de espera — Se le asignará una ventanilla
              automáticamente en cuanto se desocupe. Esta pantalla se
              actualiza de forma automática.
            </div>
          )}

          {turnoActivo.estado === 'ASIGNADO' && (
            <div className="alert alert-success">
              <strong>¡Es su turno!</strong> Acuda de inmediato a{' '}
              <strong>
                {turnoActivo.ventanilla_nombre ||
                  turnoActivo.zona_nombre}
              </strong>
              .
            </div>
          )}

          {turnoActivo.estado === 'ATENDIENDO' && (
            <div className="alert alert-info">
              Su trámite está siendo atendido actualmente en{' '}
              <strong>
                {turnoActivo.ventanilla_nombre ||
                  turnoActivo.zona_nombre}
              </strong>
              .
            </div>
          )}

          {/* ENCUESTA DE SATISFACCIÓN */}
          {turnoActivo.estado === 'ESPERANDO_ENCUESTA' && (
            <form onSubmit={handleEnviarEncuesta}>
              <div className="alert alert-success">
                La atención ha concluido. Por favor responda esta breve
                encuesta para cerrar su turno.
              </div>

              <div className="form-group">
                <label
                  className="form-label"
                  htmlFor="calificacion"
                >
                  ¿Cómo califica la atención recibida? (1 = Muy mala,
                  5 = Excelente)
                </label>

                <select
                  id="calificacion"
                  className="form-select"
                  value={calificacionGeneral}
                  onChange={(e) =>
                    setCalificacionGeneral(Number(e.target.value))
                  }
                >
                  <option value={5}>5 - Excelente</option>
                  <option value={4}>4 - Buena</option>
                  <option value={3}>3 - Regular</option>
                  <option value={2}>2 - Mala</option>
                  <option value={1}>1 - Muy mala</option>
                </select>
              </div>

              <div className="form-group">
                <label className="form-label" htmlFor="espera">
                  ¿Cómo califica el tiempo de espera? (1 = Muy lento,
                  5 = Muy rápido)
                </label>

                <select
                  id="espera"
                  className="form-select"
                  value={tiempoEspera}
                  onChange={(e) =>
                    setTiempoEspera(Number(e.target.value))
                  }
                >
                  <option value={5}>5 - Muy rápido</option>
                  <option value={4}>4 - Adecuado</option>
                  <option value={3}>3 - Regular</option>
                  <option value={2}>2 - Lento</option>
                  <option value={1}>1 - Muy lento</option>
                </select>
              </div>

              <div className="form-group">
                <label
                  className="form-label"
                  htmlFor="comentario"
                >
                  Comentarios adicionales (opcional)
                </label>

                <textarea
                  id="comentario"
                  className="form-textarea"
                  rows={3}
                  maxLength={500}
                  value={comentario}
                  onChange={(e) =>
                    setComentario(e.target.value)
                  }
                />
              </div>

              <button
                type="submit"
                className="btn btn-primary"
                disabled={enviando}
              >
                {enviando
                  ? 'Enviando encuesta...'
                  : 'Enviar encuesta y finalizar'}
              </button>
            </form>
          )}

          {/* TURNO FINALIZADO */}
          {(turnoActivo.estado === 'CERRADO' ||
            turnoActivo.estado === 'CANCELADO') && (
            <div>
              <div className="alert alert-success">
                El proceso de atención ha concluido y su turno quedó
                cerrado. Gracias por utilizar el sistema institucional.
              </div>

              <button
                type="button"
                className="btn btn-primary"
                onClick={handleReiniciarPortal}
              >
                Solicitar nuevo turno
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
