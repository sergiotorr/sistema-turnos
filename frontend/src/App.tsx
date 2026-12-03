import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { PanelFuncionarioPage } from './pages/PanelFuncionarioPage';
import { PanelJefesPage } from './pages/PanelJefesPage';
import { PantallaTurnosPage } from './pages/PantallaTurnosPage';
import { PortalCiudadanoPage } from './pages/PortalCiudadanoPage';

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        {/* Entorno 1: Portal Público Ciudadano (sin enlaces internos) */}
        <Route
          path="/"
          element={
            <div className="app-shell">
              <header className="navbar">
                <div className="navbar-brand">
                  Solicitud de Turnos
                </div>
              </header>
              <main className="main-container">
                <PortalCiudadanoPage />
              </main>
            </div>
          }
        />

        {/* Entorno 2: Monitor Público de Sala de Espera */}
        <Route path="/pantalla" element={<PantallaTurnosPage />} />

        {/* Entorno 3: Módulo Exclusivo y Restringido de Funcionarios */}
        <Route
          path="/funcionarios"
          element={
            <div className="app-shell">
              <header className="navbar" style={{ backgroundColor: '#102a43' }}>
                <div className="navbar-brand">
                  Sistema Institucional — Módulo Restringido de Funcionarios
                </div>
              </header>
              <main className="main-container">
                <PanelFuncionarioPage />
              </main>
            </div>
          }
        />

        {/* Entorno 4: Módulo Exclusivo y Restringido de Jefes */}
        <Route
          path="/jefes"
          element={
            <div className="app-shell">
              <header
                className="navbar"
                style={{
                  backgroundColor: 'var(--verde-oscuro)',
                  borderBottom: '3px solid var(--dorado)',
                }}
              >
                <div className="navbar-brand">
                  Sistema Institucional — Entorno Directivo (Jefes)
                </div>
              </header>
              <main className="main-container">
                <PanelJefesPage />
              </main>
            </div>
          }
        />

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;
