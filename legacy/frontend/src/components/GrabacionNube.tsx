import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import type { ConfigNube, EstadoNube, ModoGrabacion } from "../api/types";

// CLIP-156: quién graba los directos (esta PC o AWS), horas usadas en la nube y sus límites.

const MODOS: { valor: ModoGrabacion; etiqueta: string; ayuda: string }[] = [
  { valor: "auto", etiqueta: "Automático", ayuda: "Graba esta PC si está prendida; si está apagada, la nube." },
  { valor: "pc", etiqueta: "Solo PC", ayuda: "La nube no graba: si la PC está apagada, solo te avisa por correo." },
  { valor: "nube", etiqueta: "Solo nube", ayuda: "Graba siempre la nube, aunque la PC esté prendida. Al llegar a un límite, no graba nadie." },
];

const LIMITES: { clave: "dia_h" | "mes_h" | "total_h" | "total_gb"; etiqueta: string }[] = [
  { clave: "dia_h", etiqueta: "Horas al día por cuenta" },
  { clave: "mes_h", etiqueta: "Horas al mes por cuenta" },
  { clave: "total_h", etiqueta: "Horas al mes en total" },
  { clave: "total_gb", etiqueta: "GB al mes en total" },
];

const horas = (h: number) => h.toLocaleString("es-PE", { maximumFractionDigits: 1 });

export function GrabacionNube({ nube, onCambio }: { nube: EstadoNube; onCambio: () => void }) {
  const [editando, setEditando] = useState(false);
  const guardar = useMutation({
    mutationFn: (cambios: Partial<ConfigNube>) => api.configurarNube(cambios),
    onSuccess: (_, cambios) => {
      if (!cambios.modo) setEditando(false);
      onCambio();
    },
  });
  if (!nube.disponible) return null;
  const modo = MODOS.find((m) => m.valor === nube.modo) ?? MODOS[0];
  const bajando = nube.pendientes.find((p) => p.captura === nube.descargando);
  const conError = nube.pendientes.filter((p) => p.error);

  return (
    <div className="bloque dv-nube">
      <div className="dv-nube-fila">
        <strong id="dv-nube-titulo">¿Quién graba?</strong>
        <div className="dv-nube-modos" role="group" aria-labelledby="dv-nube-titulo">
          {MODOS.map((m) => (
            <button
              key={m.valor}
              type="button"
              className={`btn btn-chico ${m.valor === nube.modo ? "btn-primary" : "btn-secondary"}`}
              aria-pressed={m.valor === nube.modo}
              disabled={guardar.isPending}
              onClick={() => m.valor !== nube.modo && guardar.mutate({ modo: m.valor })}
            >
              {m.etiqueta}
            </button>
          ))}
        </div>
        <span className="hint">{modo.ayuda}</span>
      </div>
      <div className="dv-nube-fila">
        <span className="hint">
          {nube.consumo
            ? `Nube este mes: ${horas(nube.consumo.total_h)} de ${horas(nube.total_h)} h · ${horas(nube.consumo.total_gb)} de ${horas(nube.total_gb)} GB`
            : "Todavía no se sabe cuánto se usó de la nube."}
          {` · Cada cuenta: hasta ${horas(nube.dia_h)} h al día y ${horas(nube.mes_h)} h al mes`}
        </span>
        <button type="button" className="btn btn-secondary btn-chico" onClick={() => setEditando(!editando)}>
          {editando ? "Cerrar" : "Cambiar límites"}
        </button>
      </div>
      {editando && <Limites nube={nube} guardando={guardar.isPending} onGuardar={(c) => guardar.mutate(c)} />}
      {bajando && <p className="hint">Descargando de la nube el directo de @{bajando.usuario}...</p>}
      {conError.map((p) => (
        <p key={p.captura} className="error">
          No se pudo traer el directo de @{p.usuario}: {p.error}. Sigue guardado en la nube y se reintenta solo.
        </p>
      ))}
      {nube.error && <p className="hint">La nube no respondió la última vez: {nube.error}</p>}
      {guardar.isError && <p className="error">{(guardar.error as Error).message}</p>}
    </div>
  );
}

function Limites({
  nube,
  guardando,
  onGuardar,
}: {
  nube: EstadoNube;
  guardando: boolean;
  onGuardar: (cambios: Partial<ConfigNube>) => void;
}) {
  const [valores, setValores] = useState(() => ({
    dia_h: String(nube.dia_h),
    mes_h: String(nube.mes_h),
    total_h: String(nube.total_h),
    total_gb: String(nube.total_gb),
  }));
  const invalido = Object.values(valores).some((v) => v.trim() === "" || !(Number(v) >= 0));
  return (
    <form
      className="dv-nueva"
      onSubmit={(e) => {
        e.preventDefault();
        onGuardar({
          dia_h: Number(valores.dia_h),
          mes_h: Number(valores.mes_h),
          total_h: Number(valores.total_h),
          total_gb: Number(valores.total_gb),
        });
      }}
    >
      {LIMITES.map((l) => (
        <label key={l.clave}>
          {l.etiqueta}
          <input
            type="number"
            min={0}
            step="any"
            value={valores[l.clave]}
            onChange={(e) => setValores({ ...valores, [l.clave]: e.target.value })}
          />
        </label>
      ))}
      <button type="submit" className="btn btn-primary" disabled={guardando || invalido}>
        Guardar
      </button>
    </form>
  );
}
