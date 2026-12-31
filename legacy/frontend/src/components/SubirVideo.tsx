import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { cancelar, cerrar, enMarcha, seguir, subir, usarIgual, useSubida } from "../subida";

// CLIP-180: YouTube no deja descargar desde la nube. El operador sube el archivo y Clipeo sigue solo.

const FORMATOS = "video/*,.mkv";

function peso(b: number): string {
  return b >= 1e9 ? `${(b / 1e9).toFixed(1).replace(".", ",")} GB` : `${Math.round(b / 1e6)} MB`;
}

function falta(s: number | null): string {
  if (s === null) return "";
  return s < 60 ? " · falta menos de 1 min" : s < 3600 ? ` · faltan ${Math.round(s / 60)} min` : ` · faltan ${(s / 3600).toFixed(1).replace(".", ",")} h`;
}

/** Botón que abre el selector de archivos. */
function Elegir({ texto, clase, alElegir, desactivado }: { texto: string; clase: string; alElegir: (f: File) => void; desactivado?: boolean }) {
  return (
    <label className={`${clase} fu-elegir ${desactivado ? "desactivado" : ""}`} onClick={(e) => e.stopPropagation()}>
      {texto}
      <input type="file" accept={FORMATOS} disabled={desactivado} aria-label={texto}
             onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) alElegir(f); }} />
    </label>
  );
}

export function SubirArchivo({ nicho, id, titulo }: { nicho: string; id: string; titulo: string }) {
  const s = useSubida();
  if (s?.id === id && s.nicho === nicho && s.estado !== "error") return null;
  return <Elegir texto="Subir archivo" clase="btn" desactivado={enMarcha(s)} alElegir={(f) => void subir(nicho, id, titulo, f)} />;
}

/** Barra de la subida en curso. Se ve en todo Fuentes, sea cual sea el cliente elegido. */
export function BarraSubida() {
  const s = useSubida();
  const [seguro, setSeguro] = useState(false);
  if (!s) return null;
  const pct = s.total ? Math.floor((s.hecho / s.total) * 100) : 0;
  return (
    <div className={`fu-subida ${s.estado}`} role="status">
      <strong>{s.titulo}</strong>
      {s.estado === "listo" ? (
        <p>Video recibido. Ya está en proceso: sus clips llegarán a la revisión. <Link to={`/sesiones/${s.sesion}`}>Ver el avance</Link></p>
      ) : (
        <>
          <progress max={100} value={pct} aria-label="Avance de la subida" />
          <p>
            {s.estado === "subiendo" && (s.mensaje ?? `${pct} % · ${peso(s.hecho)} de ${peso(s.total)}${falta(s.restante_s)}. No cierres esta página.`)}
            {s.estado === "comprobando" && "Comprobando el video…"}
            {(s.estado === "error" || s.estado === "no_coincide") && s.mensaje}
          </p>
        </>
      )}
      <div className="fu-acciones">
        {s.estado === "listo" && <button className="btn" onClick={cerrar}>Cerrar</button>}
        {s.estado === "error" && <button className="btn btn-primary" onClick={seguir}>Continuar</button>}
        {s.estado === "no_coincide" && <button className="btn btn-primary" onClick={() => void usarIgual()}>Sí, es el correcto</button>}
        {s.estado !== "listo" && s.estado !== "comprobando" && (
          <button className="btn" onBlur={() => setSeguro(false)}
                  onClick={() => { if (seguro) { setSeguro(false); void cancelar(); } else setSeguro(true); }}>
            {seguro ? "¿Borrar lo subido? Confirmar" : "Cancelar"}
          </button>
        )}
      </div>
    </div>
  );
}

/** Un video que no salió en la búsqueda. */
export function SubirOtro({ nicho, cliente, alRegistrar }: { nicho: string; cliente: string; alRegistrar: () => void }) {
  const s = useSubida();
  const [archivo, setArchivo] = useState<File | null>(null);
  const [titulo, setTitulo] = useState("");
  const [link, setLink] = useState("");
  const [fecha, setFecha] = useState("");
  const [rol, setRol] = useState("propio");
  const [canal, setCanal] = useState("");
  const [error, setError] = useState("");

  const elegir = (f: File) => {
    setArchivo(f);
    if (!titulo) setTitulo(f.name.replace(/\.[^.]+$/, "").replace(/_+/g, " ").trim());
  };
  const enviar = async () => {
    if (!archivo) return;
    setError("");
    try {
      const { id } = await api.registrarVideo(nicho, {
        titulo, link, fecha, rol, canal: rol === "medios" ? canal : "", nombre: archivo.name, bytes: archivo.size,
      });
      void subir(nicho, id, titulo, archivo);
      setArchivo(null); setTitulo(""); setLink(""); setFecha(""); setCanal("");
      alRegistrar();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <details className="plegable fu-otro">
      <summary>Subir otro video</summary>
      <p className="hint">Para un video que no aparece en la lista. Al terminar de subir, se procesa solo.</p>
      <div className="fu-formulario">
        <Elegir texto={archivo ? `${archivo.name} (${peso(archivo.size)})` : "Elegir archivo"} clase="btn" alElegir={elegir} />
        <label>Título<input value={titulo} onChange={(e) => setTitulo(e.target.value)} /></label>
        <label>Enlace (opcional)<input value={link} placeholder="https://…" onChange={(e) => setLink(e.target.value)} /></label>
        <label>Fecha en que se grabó (opcional)<input type="date" value={fecha} onChange={(e) => setFecha(e.target.value)} /></label>
        <label>¿De quién es el video?
          <select value={rol} onChange={(e) => setRol(e.target.value)}>
            <option value="propio">De {cliente}</option>
            <option value="medios">De TV o prensa, sobre {cliente}</option>
          </select>
        </label>
        {rol === "medios" && <label>Canal o medio<input value={canal} onChange={(e) => setCanal(e.target.value)} /></label>}
      </div>
      {error && <div className="pub-alerta pub-alerta-error">{error}</div>}
      <button className="btn btn-primary" onClick={() => void enviar()} disabled={!archivo || !titulo.trim() || enMarcha(s)}>
        Subir y procesar
      </button>
      {enMarcha(s) && <span className="hint"> Espera a que termine la subida en curso.</span>}
    </details>
  );
}
