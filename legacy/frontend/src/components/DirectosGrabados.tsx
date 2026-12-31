import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { CapturaDirecto, ClienteDirectos, EstadoNube, SituacionDirecto, TrozoDirecto } from "../api/types";
import { useCliente } from "../cliente";

// CLIP-162: lo grabado, de un vistazo. Una fila por directo; los trozos y el video se abren a pedido.

type Filtro = "pendientes" | "procesados" | "todos";
type Fila = CapturaDirecto & { cliente: string };

const FILTROS: { valor: Filtro; etiqueta: string; incluye: (c: CapturaDirecto) => boolean }[] = [
  { valor: "pendientes", etiqueta: "Por procesar", incluye: (c) => !["listo", "vacia"].includes(c.situacion) },
  { valor: "procesados", etiqueta: "Procesados", incluye: (c) => c.situacion === "listo" },
  { valor: "todos", etiqueta: "Todos", incluye: () => true },
];

const plural = (n: number, palabra: string) => `${n} ${palabra}${n === 1 ? "" : "s"}`;

function segundos(desde?: string, hasta?: string | null): number {
  if (!desde || !hasta) return 0;
  return Math.max(0, Math.round((new Date(hasta).getTime() - new Date(desde).getTime()) / 1000));
}

function duracion(s: number): string {
  if (s < 60) return `${s} s`;
  const min = Math.round(s / 60);
  return min < 60 ? `${min} min` : `${Math.floor(min / 60)} h ${min % 60} min`;
}

function peso(bytes: number): string {
  const mb = bytes / 1_048_576;
  return mb >= 1024 ? `${(mb / 1024).toFixed(1)} GB` : `${mb.toFixed(0)} MB`;
}

const hora = (iso: string) => new Date(iso).toLocaleTimeString("es-PE", { hour: "numeric", minute: "2-digit" });

function dia(iso: string): string {
  const d = new Date(iso);
  const texto = d.toLocaleDateString("es-PE", { weekday: "long", day: "numeric", month: "long" }).replace(",", "");
  const ayer = new Date();
  ayer.setDate(ayer.getDate() - 1);
  if (d.toDateString() === new Date().toDateString()) return `Hoy, ${texto}`;
  if (d.toDateString() === ayer.toDateString()) return `Ayer, ${texto}`;
  return texto.charAt(0).toUpperCase() + texto.slice(1);
}

function etiqueta(cap: CapturaDirecto): { texto: string; clase: string } {
  const clips = cap.trozos.reduce((n, t) => n + (t.clips ?? 0), 0);
  const pedidos = cap.trozos.filter((t) => t.sesion || t.en_espera);
  const hechos = pedidos.filter((t) => t.sesion && t.sesion_estado !== "corriendo").length;
  const textos: Record<SituacionDirecto, { texto: string; clase: string }> = {
    grabando: { texto: "En vivo", clase: "pill-vivo" },
    procesando: { texto: `Procesando ${Math.min(hechos + 1, pedidos.length)} de ${pedidos.length}`, clase: "pill-info" },
    en_espera: { texto: "En espera", clase: "pill-info" },
    fallo: { texto: "No terminó", clase: "pill-error" },
    por_procesar: { texto: "Por procesar", clase: "pill-warn" },
    listo: { texto: clips ? `Listo · ${plural(clips, "clip")}` : "Listo · sin clips", clase: clips ? "pill-ok" : "pill-muted" },
    vacia: { texto: cap.estado === "sin_directo" ? "No estaba en vivo" : "Sin video", clase: "pill-muted" },
  };
  return textos[cap.situacion];
}

export function DirectosGrabados({
  clientes,
  nube,
  onCambio,
}: {
  clientes: ClienteDirectos[];
  nube?: EstadoNube;
  onCambio: () => void;
}) {
  const [filtro, setFiltro] = useState<Filtro>("pendientes");
  const [cuenta, setCuenta] = useState("");
  const [viendo, setViendo] = useState<{ cap: Fila; trozo: TrozoDirecto } | null>(null);

  const todas: Fila[] = clientes
    .flatMap((c) => c.capturas.map((cap) => ({ ...cap, cliente: c.cliente })))
    .filter((cap) => cap.situacion !== "grabando") // lo que se graba ahora va arriba, en "en vivo"
    .sort((a, b) => b.inicio.localeCompare(a.inicio));
  const cuentas = [...new Set(todas.map((c) => c.usuario))].sort();
  const elegida = cuentas.includes(cuenta) ? cuenta : "";
  const deCuenta = todas.filter((c) => !elegida || c.usuario === elegida);
  const visibles = deCuenta.filter(FILTROS.find((f) => f.valor === filtro)!.incluye);
  const dias = [...new Set(visibles.map((c) => dia(c.inicio)))];
  const nichos = new Set(clientes.map((c) => c.nicho));

  return (
    <div className="dg">
      {nube && <EnNube nube={nube} nichos={nichos} />}
      <AvisoTranscripcion visible={todas.some((c) => c.trozos.some((t) => t.procesable || t.en_espera))} />

      <div className="dg-barra">
        <h2 className="bloque-titulo">Directos grabados</h2>
        <div className="dg-filtros" role="group" aria-label="Filtrar directos">
          {FILTROS.map((f) => (
            <button key={f.valor} type="button" aria-pressed={f.valor === filtro} onClick={() => setFiltro(f.valor)}>
              {f.etiqueta} ({deCuenta.filter(f.incluye).length})
            </button>
          ))}
        </div>
        {cuentas.length > 1 && (
          <select value={elegida} onChange={(e) => setCuenta(e.target.value)} aria-label="Cuenta">
            <option value="">Todas las cuentas</option>
            {cuentas.map((c) => (
              <option key={c} value={c}>
                @{c}
              </option>
            ))}
          </select>
        )}
      </div>

      {visibles.length === 0 && (
        <p className="hint dg-vacio">
          {todas.length === 0
            ? "Todavía no se grabó ningún directo."
            : filtro === "pendientes"
              ? "No queda ningún directo por procesar."
              : "No hay directos con este filtro."}
        </p>
      )}
      {dias.map((d) => (
        <section key={d}>
          <h3 className="dg-dia">{d}</h3>
          <ul className="dg-lista">
            {visibles
              .filter((c) => dia(c.inicio) === d)
              .map((cap) => (
                <Directo
                  key={cap.carpeta}
                  cap={cap}
                  conCliente={clientes.length > 1}
                  onVer={(trozo) => setViendo({ cap, trozo })}
                  onCambio={onCambio}
                />
              ))}
          </ul>
        </section>
      ))}
      {viendo && <Reproductor {...viendo} onCerrar={() => setViendo(null)} />}
    </div>
  );
}

function EnNube({ nube, nichos }: { nube: EstadoNube; nichos: Set<string> }) {
  const pendientes = nube.pendientes.filter((p) => nichos.has(p.nicho));
  return (
    <>
      {pendientes.map((p) => {
        const bajando = p.captura === nube.descargando;
        const vivo = p.estado === "grabando";
        return (
          <div key={p.captura} className={`dg-nube ${vivo ? "dg-nube-vivo" : ""}`}>
            <span className={`pill ${vivo ? "pill-vivo" : p.error ? "pill-error" : "pill-info"}`}>
              {vivo ? "En vivo" : bajando ? (nube.uniendo ? "Uniendo el video" : "Descargando") : p.error ? "Error" : "En la nube"}
            </span>
            <strong>@{p.usuario}</strong>
            <span>
              {vivo
                ? `Lo graba la nube${p.inicio ? ` desde las ${hora(p.inicio)}` : ""} y se descarga solo cuando termine.`
                : p.error && !bajando
                  ? `No se pudo descargar: ${p.error}. Sigue guardado en la nube y se reintenta solo.`
                  : "Ya terminó. Aparece en la lista cuando quede completo en la PC."}
            </span>
          </div>
        );
      })}
    </>
  );
}

function AvisoTranscripcion({ visible }: { visible: boolean }) {
  const queryClient = useQueryClient();
  const estado = useQuery({ queryKey: ["estado"], queryFn: () => api.getEstado(), refetchInterval: 60000 });
  const usarGroq = useMutation({
    mutationFn: () => api.updateEnv({ TRANSCRIPCION_MOTOR: "groq" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["estado"] });
      queryClient.invalidateQueries({ queryKey: ["env"] });
    },
  });
  const t = estado.data?.transcripcion;
  if (!visible || !t || t.listo) return null;
  return (
    <div className="dg-aviso" role="status">
      <span>
        {t.motor === "colab"
          ? "La transcripción está en Colab, Colab está apagado y no hay llave de Groq. Si procesas ahora, va a fallar."
          : `Groq no está listo: ${t.motivo}. Colab tampoco responde. Si procesas ahora, va a fallar.`}
      </span>
      {t.motor === "colab" && (
        <button type="button" className="btn btn-secondary btn-chico" onClick={() => usarGroq.mutate()} disabled={usarGroq.isPending}>
          Usar Groq
        </button>
      )}
      {usarGroq.isError && <span className="error">{(usarGroq.error as Error).message}</span>}
    </div>
  );
}

function Directo({
  cap,
  conCliente,
  onVer,
  onCambio,
}: {
  cap: Fila;
  conCliente: boolean;
  onVer: (trozo: TrozoDirecto) => void;
  onCambio: () => void;
}) {
  const { ruta } = useCliente();
  const [abierto, setAbierto] = useState(false);
  const [quitados, setQuitados] = useState<string[]>([]);
  const [sinImagen, setSinImagen] = useState(false);
  const procesables = cap.trozos.filter((t) => t.procesable);
  const elegidos = procesables.filter((t) => !quitados.includes(t.id));
  const procesar = useMutation({
    mutationFn: () => api.procesarCaptura(cap.carpeta, elegidos.map((t) => t.id)),
    onSuccess: () => {
      setQuitados([]);
      onCambio();
    },
  });
  const conVideo = cap.trozos.filter((t) => t.hay_video);
  const sesiones = cap.trozos.filter((t) => t.sesion && t.sesion_estado !== "borrada");
  const pill = etiqueta(cap);
  const idTrozos = `trozos-${cap.carpeta}`;
  const alternar = (id: string) => setQuitados((q) => (q.includes(id) ? q.filter((x) => x !== id) : [...q, id]));

  return (
    <li className="dg-directo">
      <div className="dg-fila">
        <button
          type="button"
          className="dg-mini"
          onClick={() => onVer(conVideo[0])}
          disabled={conVideo.length === 0}
          aria-label={`Ver el directo de @${cap.usuario} de las ${hora(cap.inicio)}`}
        >
          {conVideo.length > 0 && !sinImagen && (
            <img src={api.miniaturaDirectoUrl(cap.carpeta)} alt="" loading="lazy" onError={() => setSinImagen(true)} />
          )}
        </button>
        <div className="dg-datos">
          <div>
            <strong>@{cap.usuario}</strong> <span className="dg-suave">· {hora(cap.inicio)}</span>
          </div>
          <div className="dg-suave">
            {[
              conCliente && cap.cliente,
              duracion(segundos(cap.inicio, cap.fin)),
              cap.trozos.length > 0 && plural(cap.trozos.length, "trozo"),
              cap.trozos.length > 0 && peso(cap.trozos.reduce((n, t) => n + (t.bytes || 0), 0)),
              cap.origen === "nube" ? "grabado en la nube" : "grabado en la PC",
            ]
              .filter(Boolean)
              .join(" · ")}
          </div>
          {(cap.estado === "error" || cap.estado === "interrumpido") && <div className="dg-suave">{cap.motivo}</div>}
        </div>
        <div className="dg-estado">
          <span className={`pill ${pill.clase}`}>{pill.texto}</span>
        </div>
        <div className="dg-accion">
          {procesables.length > 0 ? (
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => procesar.mutate()}
              disabled={procesar.isPending || elegidos.length === 0}
            >
              {elegidos.length === cap.trozos.length ? "Procesar" : `Procesar ${elegidos.length} de ${cap.trozos.length}`}
            </button>
          ) : sesiones.length === 1 ? (
            <Link className="btn btn-secondary" to={ruta(`/sesiones/${sesiones[0].sesion}`)}>
              {cap.situacion === "listo" ? "Ver clips" : "Ver sesión"}
            </Link>
          ) : sesiones.length > 1 ? (
            <button type="button" className="btn btn-secondary" onClick={() => setAbierto(!abierto)}>
              Ver sesiones
            </button>
          ) : null}
        </div>
        <button
          type="button"
          className="dg-abrir"
          aria-expanded={abierto}
          aria-controls={idTrozos}
          aria-label={`Trozos del directo de @${cap.usuario} de las ${hora(cap.inicio)}`}
          onClick={() => setAbierto(!abierto)}
          disabled={cap.trozos.length === 0}
        >
          ›
        </button>
      </div>
      {procesar.isError && <p className="error dg-error">{(procesar.error as Error).message}</p>}
      {abierto && (
        <ol className="dg-trozos" id={idTrozos}>
          {cap.trozos.map((t, i) => (
            <li key={t.id}>
              {t.procesable ? (
                <input
                  type="checkbox"
                  checked={!quitados.includes(t.id)}
                  onChange={() => alternar(t.id)}
                  aria-label={`Procesar el trozo ${i + 1}`}
                />
              ) : (
                <span />
              )}
              <span>Trozo {i + 1}</span>
              <span className="dg-suave">{t.inicio ? hora(t.inicio) : ""}</span>
              <span className="dg-suave">{t.inicio ? duracion(segundos(t.inicio, t.fin)) : ""}</span>
              <span className="dg-suave">{detalle(t)}</span>
              <span className="dg-enlaces">
                {t.hay_video && (
                  <button type="button" className="btn-link" onClick={() => onVer(t)}>
                    Ver video
                  </button>
                )}
                {t.sesion && t.sesion_estado !== "borrada" && <Link to={ruta(`/sesiones/${t.sesion}`)}>Ver sesión</Link>}
              </span>
            </li>
          ))}
        </ol>
      )}
    </li>
  );
}

function detalle(t: TrozoDirecto): string {
  if (t.omitido) return t.omitido;
  if (t.sesion_estado === "borrada") return "sesión eliminada";
  if (t.sesion_estado === "corriendo") return "procesando";
  if (t.sesion_estado === "finalizado" || t.sesion_estado === "esperando_revision") return t.clips ? plural(t.clips, "clip") : "sin clips";
  if (t.sesion) return "no terminó";
  if (t.en_espera) return "en espera";
  return t.hay_video ? peso(t.bytes) : "video original ya borrado";
}

function Reproductor({ cap, trozo, onCerrar }: { cap: Fila; trozo: TrozoDirecto; onCerrar: () => void }) {
  const dialogo = useRef<HTMLDialogElement>(null);
  const [actual, setActual] = useState(trozo);
  const [fallo, setFallo] = useState(false);
  const conVideo = cap.trozos.filter((t) => t.hay_video);
  useEffect(() => {
    dialogo.current?.showModal();
  }, []);
  return (
    <dialog
      ref={dialogo}
      className="dg-video"
      aria-label={`Directo de @${cap.usuario}`}
      onClose={onCerrar}
      onClick={(e) => e.target === dialogo.current && dialogo.current?.close()}
    >
      <div className="dg-video-cabecera">
        <span>
          <strong>@{cap.usuario}</strong> <span className="dg-suave">· {hora(actual.inicio ?? cap.inicio)}</span>
        </span>
        <button type="button" className="btn btn-secondary btn-chico" onClick={() => dialogo.current?.close()}>
          Cerrar
        </button>
      </div>
      <video
        key={actual.id}
        src={api.videoDirectoUrl(cap.carpeta, actual.id)}
        controls
        autoPlay
        playsInline
        onError={() => setFallo(true)}
      />
      {fallo && <p className="error">No se pudo reproducir este video.</p>}
      {conVideo.length > 1 && (
        <div className="dg-video-trozos">
          {conVideo.map((t) => (
            <button
              key={t.id}
              type="button"
              className={`btn btn-chico ${t.id === actual.id ? "btn-primary" : "btn-secondary"}`}
              aria-pressed={t.id === actual.id}
              onClick={() => {
                setFallo(false);
                setActual(t);
              }}
            >
              Trozo {cap.trozos.indexOf(t) + 1}
            </button>
          ))}
        </div>
      )}
    </dialog>
  );
}
