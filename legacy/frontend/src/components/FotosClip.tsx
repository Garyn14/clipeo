import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import type { PointerEvent } from "react";
import { api } from "../api/client";
import type { ImagenClip, InfoImagen } from "../api/types";

/** Clip corto: la foto suele ir todo el clip; más largo, solo al nombrar el producto (regla de CLIP-144) */
const CLIP_CORTO_S = 25;
const FOTO_S = 8;
const MIN_ANCHO = 0.08;

const redondear = (n: number) => Math.round(n * 100) / 100;
const entre = (n: number, a: number, b: number) => Math.min(Math.max(n, a), b);

/** Segundo del clip → segundo del video (un montaje tiene varias partes) */
function alVideo(s: number, tramos: [number, number][]): number {
  let resto = s;
  for (const [a, b] of tramos) {
    if (resto <= b - a) return a + resto;
    resto -= b - a;
  }
  return tramos[tramos.length - 1][1];
}

function alClip(v: number, tramos: [number, number][]): number {
  let antes = 0;
  for (const [a, b] of tramos) {
    if (v >= a && v <= b) return antes + v - a;
    antes += b - a;
  }
  return v < tramos[0][0] ? v - tramos[0][0] : antes;
}

/** CLIP-144: elegir la foto que va abajo. Sale de un cuadro del mismo video. */
export function FotosClip({
  sessionId,
  clipId,
  fotos,
  onChange,
  segundoDelClip,
}: {
  sessionId: string;
  clipId: string;
  fotos: ImagenClip[];
  onChange: (fotos: ImagenClip[]) => void;
  segundoDelClip: () => number;
}) {
  const infoQuery = useQuery({
    queryKey: ["imagen", sessionId, clipId],
    queryFn: () => api.infoImagen(sessionId, clipId),
    staleTime: 0,
  });
  const info = infoQuery.data;

  if (infoQuery.isLoading) return <p className="hint">Foto abajo: revisando el video...</p>;
  if (infoQuery.isError || !info)
    return <p className="hint">Foto abajo: {(infoQuery.error as Error)?.message ?? "no disponible"}</p>;

  const duracion = info.tramos.reduce((s, [a, b]) => s + b - a, 0);
  const cambiar = (i: number, foto: ImagenClip) => onChange(fotos.map((f, j) => (j === i ? foto : f)));

  const agregar = () => {
    const ahora = segundoDelClip();
    const t = redondear(alVideo(ahora, info.tramos));
    const ancho = 0.3;
    const alto = (ancho * info.ancho) / info.proporcion / info.alto;
    const todo = duracion <= CLIP_CORTO_S && fotos.length === 0;
    const hasta = Math.max(ahora + 1, Math.min(ahora + FOTO_S, duracion));
    onChange([
      ...fotos,
      {
        t,
        recorte: { x: (1 - ancho) / 2, y: (1 - alto) / 2, ancho },
        desde: todo ? null : t,
        hasta: todo ? null : redondear(alVideo(hasta, info.tramos)),
      },
    ]);
  };

  return (
    <fieldset className="fotos-clip">
      <legend>Foto abajo</legend>
      {!info.disponible && <p className="hint">{info.motivo}</p>}
      {fotos.map((foto, i) => (
        <EditorFoto
          key={i}
          numero={i + 1}
          foto={foto}
          info={info}
          duracion={duracion}
          sessionId={sessionId}
          clipId={clipId}
          segundoDelClip={segundoDelClip}
          onChange={(f) => cambiar(i, f)}
          onQuitar={() => onChange(fotos.filter((_, j) => j !== i))}
        />
      ))}
      {info.disponible && fotos.length < info.max_fotos && (
        <>
          <button type="button" className="btn btn-secondary" onClick={agregar}>
            {fotos.length ? "Agregar otra foto" : "Agregar foto"}
          </button>
          {fotos.length === 0 && (
            <p className="hint">Pausa el clip donde se vea bien el producto y agrégala: toma ese cuadro del video.</p>
          )}
        </>
      )}
    </fieldset>
  );
}

function EditorFoto({
  numero,
  foto,
  info,
  duracion,
  sessionId,
  clipId,
  segundoDelClip,
  onChange,
  onQuitar,
}: {
  numero: number;
  foto: ImagenClip;
  info: InfoImagen;
  duracion: number;
  sessionId: string;
  clipId: string;
  segundoDelClip: () => number;
  onChange: (foto: ImagenClip) => void;
  onQuitar: () => void;
}) {
  const marco = useRef<HTMLDivElement>(null);
  const arrastre = useRef<{ x: number; y: number; rx: number; ry: number } | null>(null);
  // El cuadro se pide cuando se deja de mover el tiempo, no en cada clic
  const [tPedido, setTPedido] = useState(foto.t);
  const [falloT, setFalloT] = useState<number | null>(null);
  useEffect(() => {
    const espera = setTimeout(() => setTPedido(foto.t), 250);
    return () => clearTimeout(espera);
  }, [foto.t]);

  const { recorte } = foto;
  const altoDe = (ancho: number) => (ancho * info.ancho) / info.proporcion / info.alto;
  const anchoMax = Math.min(1, (info.alto * info.proporcion) / info.ancho);
  const alto = altoDe(recorte.ancho);

  const mover = (t: number) => onChange({ ...foto, t: redondear(entre(t, 0, info.duracion_video ?? t)) });
  const recortar = (x: number, y: number, ancho: number) =>
    onChange({
      ...foto,
      recorte: { x: entre(x, 0, 1 - ancho), y: entre(y, 0, Math.max(0, 1 - altoDe(ancho))), ancho },
    });
  const cambiarTamano = (ancho: number) =>
    recortar(recorte.x + (recorte.ancho - ancho) / 2, recorte.y + (alto - altoDe(ancho)) / 2, ancho);

  const nitidoMutation = useMutation({
    mutationFn: () => api.cuadroNitido(sessionId, clipId, foto.t, recorte),
    onSuccess: ({ t }) => mover(t),
  });

  const agarrar = (e: PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    arrastre.current = { x: e.clientX, y: e.clientY, rx: recorte.x, ry: recorte.y };
  };
  const arrastrar = (e: PointerEvent<HTMLDivElement>) => {
    const caja = marco.current?.getBoundingClientRect();
    if (!arrastre.current || !caja) return;
    const { x, y, rx, ry } = arrastre.current;
    recortar(rx + (e.clientX - x) / caja.width, ry + (e.clientY - y) / caja.height, recorte.ancho);
  };
  const soltar = () => {
    arrastre.current = null;
  };

  const fija = foto.desde === null;
  const enClip = (v: number | null) => (v === null ? 0 : redondear(alClip(v, info.tramos)));
  const ponerMomento = (cual: "desde" | "hasta", segundo: number) =>
    onChange({ ...foto, [cual]: redondear(alVideo(entre(segundo, 0, duracion), info.tramos)) });
  const momentoMal = !fija && (foto.hasta ?? 0) - (foto.desde ?? 0) < 0.5;

  return (
    <div className="foto-editor">
      <div className="foto-cabecera">
        <strong>Foto {numero}</strong>
        <button type="button" className="btn btn-secondary" onClick={onQuitar}>
          Quitar
        </button>
      </div>

      <div className="foto-marco" ref={marco} style={{ aspectRatio: `${info.ancho} / ${info.alto}` }}>
        <img
          src={api.cuadroUrl(sessionId, clipId, tPedido)}
          alt={`Cuadro del video en el segundo ${tPedido}`}
          draggable={false}
          onError={() => setFalloT(tPedido)}
        />
        <div
          className="foto-recorte"
          style={{
            left: `${recorte.x * 100}%`,
            top: `${recorte.y * 100}%`,
            width: `${recorte.ancho * 100}%`,
            height: `${alto * 100}%`,
          }}
          onPointerDown={agarrar}
          onPointerMove={arrastrar}
          onPointerUp={soltar}
          onPointerCancel={soltar}
        />
      </div>
      {falloT === tPedido && <p className="error">No se pudo leer ese cuadro del video.</p>}
      <p className="hint">Arrastra el recuadro sobre el producto. Lo de adentro es lo que se ve abajo.</p>

      <label>
        Tamaño del recuadro
        <input
          type="range"
          min={MIN_ANCHO}
          max={anchoMax}
          step={0.01}
          value={recorte.ancho}
          onChange={(e) => cambiarTamano(Number(e.target.value))}
        />
      </label>

      <div className="foto-tiempo">
        <button type="button" className="btn btn-secondary" onClick={() => mover(foto.t - 1)}>−1 s</button>
        <button type="button" className="btn btn-secondary" onClick={() => mover(foto.t - 0.1)}>−0,1</button>
        <button type="button" className="btn btn-secondary" onClick={() => mover(foto.t + 0.1)}>+0,1</button>
        <button type="button" className="btn btn-secondary" onClick={() => mover(foto.t + 1)}>+1 s</button>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => mover(alVideo(segundoDelClip(), info.tramos))}
          title="Toma el cuadro donde está pausado el clip"
        >
          Cuadro del reproductor
        </button>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => nitidoMutation.mutate()}
          disabled={nitidoMutation.isPending}
          title="Busca, un segundo antes y después, el cuadro donde el recuadro se ve más nítido"
        >
          {nitidoMutation.isPending ? "Buscando..." : "Más nítido"}
        </button>
      </div>
      {nitidoMutation.isError && <p className="error">{(nitidoMutation.error as Error).message}</p>}

      <label>
        Cuándo se ve
        <select
          value={fija ? "todo" : "momento"}
          onChange={(e) => {
            if (e.target.value === "todo") return onChange({ ...foto, desde: null, hasta: null });
            const ahora = entre(segundoDelClip(), 0, Math.max(0, duracion - 1));
            onChange({
              ...foto,
              desde: redondear(alVideo(ahora, info.tramos)),
              hasta: redondear(alVideo(Math.min(ahora + FOTO_S, duracion), info.tramos)),
            });
          }}
        >
          <option value="todo">Todo el clip</option>
          <option value="momento">Solo al nombrarlo</option>
        </select>
      </label>
      {!fija && (
        <div className="foto-momento">
          {(["desde", "hasta"] as const).map((cual) => (
            <label key={cual}>
              {cual === "desde" ? "Entra en el segundo" : "Sale en el segundo"}
              <span>
                <input
                  type="number"
                  min={0}
                  max={duracion}
                  step={0.1}
                  value={enClip(foto[cual])}
                  onChange={(e) => ponerMomento(cual, Number(e.target.value))}
                />
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => ponerMomento(cual, segundoDelClip())}
                  title="Usa el segundo donde está pausado el clip"
                >
                  Aquí
                </button>
              </span>
            </label>
          ))}
        </div>
      )}
      {momentoMal && <p className="error">La foto tiene que salir después de entrar.</p>}
    </div>
  );
}
