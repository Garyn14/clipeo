import { useSyncExternalStore } from "react";
import { api, ErrorApi } from "./api/client";

// CLIP-180: subida de un video por partes. Vive fuera de la pantalla: cambiar de sección no la corta.
// Una a la vez. Si se corta internet reintenta sola; si se cierra la página, el mismo archivo sigue donde quedó.

const PARTE = 4 * 1024 * 1024;       // chica: con internet lento tiene que llegar antes de que CloudFront se canse de esperar
const REINTENTOS = 20;

export interface Subida {
  nicho: string;
  id: string;
  titulo: string;
  hecho: number;
  total: number;
  restante_s: number | null;
  estado: "subiendo" | "comprobando" | "listo" | "no_coincide" | "error";
  mensaje?: string;
  sesion?: string;
}

let actual: Subida | null = null;
let archivoActual: File | null = null;
let vuelta = 0;                       // cambia al cancelar o empezar otra: la anterior deja de avanzar
const oyentes = new Set<() => void>();

function poner(s: Subida | null) {
  actual = s;
  oyentes.forEach((f) => f());
}

const avisarAlSalir = (e: BeforeUnloadEvent) => e.preventDefault();
const espera = (ms: number) => new Promise((r) => setTimeout(r, ms));
const texto = (e: unknown) => (e instanceof Error ? e.message : String(e));

export const enMarcha = (s: Subida | null) => s?.estado === "subiendo" || s?.estado === "comprobando";

export function useSubida(): Subida | null {
  return useSyncExternalStore((f) => { oyentes.add(f); return () => { oyentes.delete(f); }; }, () => actual);
}

async function terminar(mia: number, aunqueDifiera: boolean) {
  if (!actual) return;
  poner({ ...actual, estado: "comprobando", restante_s: null, mensaje: undefined });
  try {
    const r = await api.terminarSubida(actual.nicho, actual.id, aunqueDifiera);
    if (mia === vuelta && actual) poner({ ...actual, estado: "listo", sesion: r.sesion });
  } catch (e) {
    if (mia !== vuelta || !actual) return;
    poner({ ...actual, estado: e instanceof ErrorApi && e.codigo === 409 ? "no_coincide" : "error", mensaje: texto(e) });
  }
}

export async function subir(nicho: string, id: string, titulo: string, archivo: File) {
  if (enMarcha(actual)) return;
  const mia = ++vuelta;
  archivoActual = archivo;
  poner({ nicho, id, titulo, hecho: 0, total: archivo.size, restante_s: null, estado: "subiendo" });
  window.addEventListener("beforeunload", avisarAlSalir);
  try {
    let { recibido: hecho } = await api.empezarSubida(nicho, id, { nombre: archivo.name, bytes: archivo.size });
    const desde = hecho, t0 = Date.now();
    let fallos = 0;
    while (hecho < archivo.size) {
      if (mia !== vuelta || !actual) return;
      const seg = (Date.now() - t0) / 1000;
      const restante = hecho > desde && seg > 5 ? ((archivo.size - hecho) / (hecho - desde)) * seg : null;
      poner({ ...actual, hecho, restante_s: restante, mensaje: undefined });
      try {
        hecho = (await api.subirParte(nicho, id, hecho, archivo.slice(hecho, hecho + PARTE))).recibido;
        fallos = 0;
      } catch (e) {
        if (mia !== vuelta || !actual) return;
        const definitivo = e instanceof ErrorApi && e.codigo < 500;
        if (definitivo || ++fallos > REINTENTOS) throw e;
        poner({ ...actual, restante_s: null, mensaje: "Se cortó la conexión. Reintentando…" });
        await espera(Math.min(fallos * 3000, 15000));
      }
    }
    if (mia !== vuelta || !actual) return;
    poner({ ...actual, hecho });
    await terminar(mia, false);
  } catch (e) {
    if (mia === vuelta && actual) poner({ ...actual, estado: "error", restante_s: null, mensaje: texto(e) });
  } finally {
    if (mia === vuelta) window.removeEventListener("beforeunload", avisarAlSalir);
  }
}

export const seguir = () => { if (actual && archivoActual) void subir(actual.nicho, actual.id, actual.titulo, archivoActual); };
export const usarIgual = () => terminar(vuelta, true);

/** Deja de subir y borra lo que llegó. */
export async function cancelar() {
  const s = actual;
  cerrar();
  if (s) await api.cancelarSubida(s.nicho, s.id).catch(() => undefined);
}

export function cerrar() {
  vuelta++;
  archivoActual = null;
  window.removeEventListener("beforeunload", avisarAlSalir);
  poner(null);
}
