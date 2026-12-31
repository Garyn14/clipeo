import { NavLink, Route, Routes, useNavigate } from "react-router-dom";
import "./App.css";
import { useCliente, useClientes } from "./cliente";
import { CerrarSesion } from "./components/Acceso";
import { ApagarMaquina } from "./components/ApagarMaquina";
import { EstadoOperacion, useErroresPendientes } from "./components/ui";
import { AjustesCliente } from "./pages/AjustesCliente";
import { Configuracion } from "./pages/Configuracion";
import { DetalleSesion } from "./pages/DetalleSesion";
import { Directos } from "./pages/Directos";
import { Errores } from "./pages/Errores";
import { Fuentes } from "./pages/Fuentes";
import { Negocio } from "./pages/Negocio";
import { EstadoCorrida } from "./pages/EstadoCorrida";
import { NuevaCorrida } from "./pages/NuevaCorrida";
import { NuevoCliente } from "./pages/NuevoCliente";
import { Portada } from "./pages/Portada";
import { Publicaciones } from "./pages/Publicaciones";
import { RevisionClips } from "./pages/RevisionClips";
import { Sesiones } from "./pages/Sesiones";

const enlace = ({ isActive }: { isActive: boolean }) => (isActive ? "nav-enlace active" : "nav-enlace");

function App() {
  const navigate = useNavigate();
  const { nicho, seccion, ruta } = useCliente();
  const clientes = useClientes();
  const errores = useErroresPendientes(nicho);
  return (
    <div className="app">
      <aside className="sidebar">
        <NavLink to="/" className="marca" end>
          <span className="marca-punto" aria-hidden="true" />
          <span className="marca-nombre">
            Idea Millonaria
            <span className="marca-sub">clipeo · panel</span>
          </span>
        </NavLink>

        <label className="nav-cliente">
          <span className="nav-grupo-titulo">Cliente</span>
          <select
            value={nicho ?? ""}
            onChange={(e) => navigate(e.target.value ? `/c/${encodeURIComponent(e.target.value)}/${seccion}` : `/${seccion}`)}
          >
            <option value="">Todos</option>
            {clientes.map((c) => (
              <option key={c.nicho} value={c.nicho}>
                {c.nombre}
              </option>
            ))}
            {nicho && clientes.length > 0 && !clientes.some((c) => c.nicho === nicho) && <option value={nicho}>{nicho}</option>}
          </select>
        </label>

        <nav className="nav-grupos">
          <div className="nav-grupo">
            <span className="nav-grupo-titulo">Producción</span>
            <NavLink to={ruta("/nueva")} className={enlace}>
              Nueva corrida
            </NavLink>
            <NavLink to={ruta("/fuentes")} className={enlace}>
              Fuentes
            </NavLink>
            <NavLink to={ruta("/directos")} className={enlace}>
              Directos
            </NavLink>
            <NavLink to={ruta("/sesiones")} className={enlace}>
              Sesiones
            </NavLink>
            <NavLink to={ruta("/errores")} className={enlace}>
              Errores
              {errores > 0 && <span className="nav-contador">{errores}</span>}
            </NavLink>
          </div>
          <div className="nav-grupo">
            <span className="nav-grupo-titulo">Distribución</span>
            <NavLink to={ruta("/publicaciones")} className={enlace}>
              Publicaciones
            </NavLink>
          </div>
          <div className="nav-grupo">
            <span className="nav-grupo-titulo">Resultados</span>
            <NavLink to={ruta("/negocio")} className={enlace}>
              Negocio
            </NavLink>
          </div>
          <div className="nav-grupo">
            <span className="nav-grupo-titulo">Ajustes</span>
            {nicho && (
              <NavLink to={ruta("/ajustes")} className={enlace}>
                Ajustes del cliente
              </NavLink>
            )}
            <NavLink to="/configuracion" className={enlace}>
              Configuración general
            </NavLink>
          </div>
        </nav>

        <EstadoOperacion />
        <ApagarMaquina />
        <CerrarSesion />
      </aside>

      {/* La clave por cliente reinicia filtros y selecciones: nada elegido en uno pasa a otro */}
      <main className="contenido" key={nicho ?? "todos"}>
        <Routes>
          <Route path="/" element={<Portada />} />
          <Route path="/clientes/nuevo" element={<NuevoCliente />} />
          <Route path="/nueva" element={<NuevaCorrida />} />
          <Route path="/runs/:runId" element={<EstadoCorrida />} />
          <Route path="/fuentes" element={<Fuentes />} />
          <Route path="/directos" element={<Directos />} />
          <Route path="/negocio" element={<Negocio />} />
          <Route path="/negocio/:nicho" element={<Negocio />} />
          <Route path="/sesiones" element={<Sesiones />} />
          <Route path="/sesiones/:sessionId" element={<DetalleSesion />} />
          <Route path="/sesiones/:sessionId/revision" element={<RevisionClips />} />
          <Route path="/errores" element={<Errores />} />
          <Route path="/publicaciones" element={<Publicaciones />} />
          <Route path="/publicaciones/:nicho" element={<Publicaciones />} />
          <Route path="/publicaciones/:nicho/:plataforma" element={<Publicaciones />} />
          <Route path="/configuracion" element={<Configuracion />} />
          <Route path="/c/:cliente">
            <Route index element={<Sesiones />} />
            <Route path="nueva" element={<NuevaCorrida />} />
            <Route path="fuentes" element={<Fuentes />} />
            <Route path="directos" element={<Directos />} />
            <Route path="sesiones" element={<Sesiones />} />
            <Route path="sesiones/:sessionId" element={<DetalleSesion />} />
            <Route path="sesiones/:sessionId/revision" element={<RevisionClips />} />
            <Route path="errores" element={<Errores />} />
            <Route path="publicaciones" element={<Publicaciones />} />
            <Route path="publicaciones/:plataforma" element={<Publicaciones />} />
            <Route path="negocio" element={<Negocio />} />
            <Route path="ajustes" element={<AjustesCliente />} />
          </Route>
        </Routes>
      </main>
    </div>
  );
}

export default App;
