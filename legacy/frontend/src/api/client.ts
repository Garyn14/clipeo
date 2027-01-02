import type { EstadoAcceso, MedicionNegocio, ClienteFuentes, FilaNegocioGlobal, FuentesNicho, ReporteNegocio, ResultadoLink, ResumenEjecucion, TipoFuente, VistaPreviaCanal,
  Canal,
  AltaCliente,
  ClientePanel,
  NuevoClienteBody,
  EdicionCliente,
  ClipView,
  CuentaPublicacion,
  DetallePaso,
  DiscardClipBody,
  EditClipBody,
  InfoImagen,
  EnvField,
  CuentaDirecto,
  ResumenDirectos,
  ConfigNube,
  EstadoOperacion,
  CuentaClaude,
  PerfilClaude,
  ErrorFila,
  NombrePaso,
  Plataforma,
  Publicacion,
  PublicacionDetalle,
  ReintentoLoteResultado,
  ResumenPublicaciones,
  RevisionMotor,
  RevisionTemas,
  RunLaunchBody,
  RunStatus,
  SessionDetail,
  SessionSummary,
} from "./types";

export const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "http://localhost:8000";

/** CLIP-174: solo en la nube; con la máquina apagada, la función que la enciende */
const ENCENDER_URL = import.meta.env.VITE_ENCENDER_URL as string | undefined;
export const SE_PUEDE_ENCENDER = Boolean(ENCENDER_URL);

/** CLIP-172: el servidor respondió 401; lo escucha components/Acceso.tsx */
export const EVENTO_SIN_SESION = "clipeo:sin-sesion";

// En la URL, un paso de sesión (descarga, plan...) va con chunk "_"
const SIN_CHUNK = "_";

// CLIP-177: tras 15 min sin tocar la pantalla, el servidor deja de contarla como "alguien usando el panel"
const QUIETO_MS = 15 * 60_000;
let ultimoToque = Date.now();
for (const e of ["pointerdown", "pointermove", "keydown", "wheel"]) {
  window.addEventListener(e, () => { ultimoToque = Date.now(); }, { passive: true });
}

/** Error del servidor con su código (0: no hubo respuesta). */
export class ErrorApi extends Error {
  codigo: number;
  constructor(mensaje: string, codigo: number) {
    super(mensaje);
    this.codigo = codigo;
  }
}

async function request<T>(path: string, init?: RequestInit, base = API_BASE): Promise<T> {
  const res = await fetch(`${base}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(Date.now() - ultimoToque > QUIETO_MS ? { "X-Clipeo-Quieto": "1" } : {}),
    },
    credentials: "include",
    ...init,
  });
  if (!res.ok) {
    if (res.status === 401 && base === API_BASE && !path.startsWith("/acceso/")) window.dispatchEvent(new Event(EVENTO_SIN_SESION));
    const body = await res.json().catch(() => ({}));
    const detail = body.detail;
    const mensaje =
      typeof detail === "string" ? detail : detail?.mensaje ?? `Error ${res.status} en ${path}`;
    throw new ErrorApi(mensaje, res.status);
  }
  return res.json() as Promise<T>;
}

function query(params: Record<string, string | boolean | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== "") q.set(k, String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : "";
}

export const api = {
  // CLIP-172: entrar y salir
  getAcceso: () => request<EstadoAcceso>("/acceso/estado"),
  entrar: (body: { usuario: string; clave: string }) =>
    request<unknown>("/acceso/entrar", { method: "POST", body: JSON.stringify(body) }),
  encender: (body: { usuario: string; clave: string }) =>
    request<{ ya_encendida: boolean }>("", { method: "POST", body: JSON.stringify(body) }, ENCENDER_URL),
  salir: () => request<unknown>("/acceso/salir", { method: "POST" }),
  // CLIP-178: apagar la máquina de la nube
  getMaquina: () => request<{ se_puede_apagar: boolean; trabajando: boolean; programando: boolean }>("/maquina"),
  apagar: (aunque_trabaje: boolean) =>
    request<unknown>("/maquina/apagar", { method: "POST", body: JSON.stringify({ aunque_trabaje }) }),
  // S14: fuentes estáticas
  getNichosFuentes: () => request<ClienteFuentes[]>("/fuentes"),
  // CLIP-66/67: administrar fuentes
  getTiposFuente: () => request<TipoFuente[]>("/fuentes/tipos"),
  previsualizarCanal: (nicho: string, body: { plataforma: string; entrada: string }) =>
    request<VistaPreviaCanal>(`/fuentes/${nicho}/canales/previsualizar`, { method: "POST", body: JSON.stringify(body) }),
  agregarCanal: (nicho: string, body: { plataforma: string; entrada: string; rol: string; nombre?: string }) =>
    request<unknown>(`/fuentes/${nicho}/canales`, { method: "POST", body: JSON.stringify(body) }),
  editarCanal: (nicho: string, body: { url: string; activo?: boolean; rol?: string; nombre?: string }) =>
    request<unknown>(`/fuentes/${nicho}/canales`, { method: "PATCH", body: JSON.stringify(body) }),
  quitarCanal: (nicho: string, url: string) =>
    request<unknown>(`/fuentes/${nicho}/canales?url=${encodeURIComponent(url)}`, { method: "DELETE" }),
  guardarPalabras: (nicho: string, palabras: string[]) =>
    request<{ palabras: string[] }>(`/fuentes/${nicho}/palabras`, { method: "PUT", body: JSON.stringify({ palabras }) }),
  agregarLinks: (nicho: string, links: string[], rol: string) =>
    request<{ resultados: ResultadoLink[] }>(`/fuentes/${nicho}/manual`, { method: "POST", body: JSON.stringify({ links, rol }) }),
  getFuentes: (nicho: string) => request<FuentesNicho>(`/fuentes/${nicho}`),
  // S17: Negocio
  getNegocioGlobal: (mes?: string) => request<FilaNegocioGlobal[]>(`/negocio${mes ? `?mes=${mes}` : ""}`),
  getNegocio: (nicho: string, mes?: string) => request<ReporteNegocio>(`/negocio/${nicho}${mes ? `?mes=${mes}` : ""}`),
  getMedicion: (nicho: string) => request<MedicionNegocio>(`/negocio/${nicho}/medicion`),
  actualizarNegocio: (nicho: string, mes?: string) =>
    request<ReporteNegocio>(`/negocio/${nicho}/actualizar${mes ? `?mes=${mes}` : ""}`, { method: "POST" }),
  ejecutarFuentes: (nicho: string, body: { dias?: number; ultimos?: number }) =>
    request<ResumenEjecucion>(`/fuentes/${nicho}/ejecutar`, { method: "POST", body: JSON.stringify(body) }),
  descartarFuentes: (nicho: string, ids: string[]) =>
    request<{ descartados: string[] }>(`/fuentes/${nicho}/descartar`, { method: "POST", body: JSON.stringify({ ids }) }),
  // CLIP-180: subir el archivo de un video, por partes. Cada parte lleva su propia cabecera y nunca la de "nadie toca la
  // pantalla": mientras algo sube, la máquina no se apaga.
  registrarVideo: (nicho: string, body: { titulo: string; link: string; fecha: string; rol: string; canal: string; nombre: string; bytes: number }) =>
    request<{ id: string }>(`/fuentes/${nicho}/videos`, { method: "POST", body: JSON.stringify(body) }),
  empezarSubida: (nicho: string, id: string, body: { nombre: string; bytes: number }) =>
    request<{ recibido: number }>(`/fuentes/${nicho}/subidas/${encodeURIComponent(id)}`, { method: "POST", body: JSON.stringify(body) }),
  subirParte: (nicho: string, id: string, desde: number, parte: Blob) =>
    request<{ recibido: number }>(`/fuentes/${nicho}/subidas/${encodeURIComponent(id)}?desde=${desde}`, {
      method: "PUT", body: parte, headers: { "Content-Type": "application/octet-stream" },
    }),
  terminarSubida: (nicho: string, id: string, aunque_difiera: boolean) =>
    request<{ sesion: string }>(`/fuentes/${nicho}/subidas/${encodeURIComponent(id)}/terminar`, {
      method: "POST", body: JSON.stringify({ aunque_difiera }),
    }),
  cancelarSubida: (nicho: string, id: string) =>
    request<unknown>(`/fuentes/${nicho}/subidas/${encodeURIComponent(id)}`, { method: "DELETE" }),
  procesarFuentes: (nicho: string, ids: string[]) =>
    request<{ iniciado: string[]; log: string }>(`/fuentes/${nicho}/procesar`, {
      method: "POST",
      body: JSON.stringify({ ids }),
    }),

  getCanales: () => request<Canal[]>("/config/canales"),
  getClientes: () => request<ClientePanel[]>("/config/clientes"),
  crearCliente: (body: NuevoClienteBody) =>
    request<ClientePanel>("/config/clientes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  getAltaCliente: (nicho: string) => request<AltaCliente>(`/config/clientes/${encodeURIComponent(nicho)}/alta`),

  getEdicionCliente: (nicho: string) => request<EdicionCliente[]>(`/config/clientes/${encodeURIComponent(nicho)}/edicion`),
  fijarEdicionCliente: (nicho: string, key: string, valor: string) =>
    request<EdicionCliente[]>(`/config/clientes/${encodeURIComponent(nicho)}/edicion`, {
      method: "PUT",
      body: JSON.stringify({ key, valor }),
    }),
  getEnvStatus: () => request<EnvField[]>("/config/env"),
  updateEnv: (values: Record<string, string>) =>
    request<EnvField[]>("/config/env", { method: "PUT", body: JSON.stringify({ values }) }),
  // CLIP-90: directos
  getDirectos: () => request<ResumenDirectos>("/directos"),
  agregarCuentaDirecto: (nicho: string, body: { plataforma: string; usuario: string; trozo_min: number; procesar: boolean }) =>
    request<CuentaDirecto>(`/directos/${nicho}/cuentas`, { method: "POST", body: JSON.stringify(body) }),
  actualizarCuentaDirecto: (nicho: string, plataforma: string, usuario: string, cambios: { activo?: boolean; procesar?: boolean; trozo_min?: number }) =>
    request<CuentaDirecto>(`/directos/${nicho}/cuentas/${plataforma}/${usuario}`, { method: "PATCH", body: JSON.stringify(cambios) }),
  quitarCuentaDirecto: (nicho: string, plataforma: string, usuario: string) =>
    request<{ ok: boolean }>(`/directos/${nicho}/cuentas/${plataforma}/${usuario}`, { method: "DELETE" }),
  revisarDirectos: () => request<{ ok: boolean }>("/directos/revisar", { method: "POST" }),
  grabarDirecto: (nicho: string, plataforma: string, usuario: string) =>
    request<{ pid: number }>(`/directos/${nicho}/cuentas/${plataforma}/${usuario}/grabar`, { method: "POST" }),
  configurarNube: (cambios: Partial<ConfigNube>) =>
    request<ConfigNube>("/directos/nube", { method: "PUT", body: JSON.stringify(cambios) }),
  procesarCaptura: (carpeta: string, trozos: string[]) =>
    request<{ ok: boolean }>(`/directos/capturas/${carpeta}/procesar`, { method: "POST", body: JSON.stringify({ trozos }) }),
  miniaturaDirectoUrl: (carpeta: string) => `${API_BASE}/directos/capturas/${carpeta}/miniatura`,
  videoDirectoUrl: (carpeta: string, trozo: string) => `${API_BASE}/directos/capturas/${carpeta}/trozos/${trozo}/video`,
  detenerCaptura: (carpeta: string) => request<{ ok: boolean }>(`/directos/capturas/${carpeta}/detener`, { method: "POST" }),
  getEstado: (refrescar = false) => request<EstadoOperacion>(`/estado${refrescar ? "?refrescar=true" : ""}`),
  getCuentaClaude: () => request<CuentaClaude>("/config/claude"),
  crearPerfilClaude: (nombre: string) =>
    request<PerfilClaude>("/config/claude/perfiles", { method: "POST", body: JSON.stringify({ nombre }) }),
  activarPerfilClaude: (nombre: string) =>
    request<CuentaClaude>("/config/claude/activo", { method: "PUT", body: JSON.stringify({ nombre }) }),

  launchRun: (body: RunLaunchBody) =>
    request<{ run_id: string; session_id: string }>("/runs", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getRun: (runId: string, lineas = 40) => request<RunStatus>(`/runs/${runId}?lineas=${lineas}`),

  getSessions: () => request<SessionSummary[]>("/sessions"),
  getSession: (sessionId: string) => request<SessionDetail>(`/sessions/${sessionId}`),
  getSessionRuns: (sessionId: string) => request<RunStatus[]>(`/sessions/${sessionId}/runs`),

  getPaso: (sessionId: string, chunk: string | null, paso: NombrePaso) =>
    request<DetallePaso>(`/sessions/${sessionId}/pasos/${chunk ?? SIN_CHUNK}/${paso}`),
  reintentar: (sessionId: string, paso: NombrePaso, chunks?: string[]) =>
    request<{ run_id: string }>(`/sessions/${sessionId}/reintentar`, {
      method: "POST",
      body: JSON.stringify({ paso, chunks }),
    }),
  reanudar: (sessionId: string) =>
    request<{ run_id: string }>(`/sessions/${sessionId}/reanudar`, { method: "POST" }),
  reintentarLote: (items: { session_id: string; paso: NombrePaso; chunk: string | null }[]) =>
    request<ReintentoLoteResultado[]>("/sessions/reintentar-lote", {
      method: "POST",
      body: JSON.stringify({ items }),
    }),
  finalizarRevision: (sessionId: string) =>
    request<SessionDetail>(`/sessions/${sessionId}/revision/finalizar`, { method: "POST" }),

  getErrores: (filtros: { paso?: string; reintentable?: boolean; config?: string } = {}) =>
    request<ErrorFila[]>(`/errores${query(filtros)}`),

  getClips: (sessionId: string) => request<ClipView[]>(`/sessions/${sessionId}/clips`),
  clipVideoUrl: (sessionId: string, clipId: string, version?: number) =>
    `${API_BASE}/sessions/${sessionId}/clips/${clipId}/video${version ? `?v=${version}` : ""}`,
  infoImagen: (sessionId: string, clipId: string) =>
    request<InfoImagen>(`/sessions/${sessionId}/clips/${clipId}/imagen`),
  cuadroUrl: (sessionId: string, clipId: string, t: number) =>
    `${API_BASE}/sessions/${sessionId}/clips/${clipId}/cuadro?t=${t.toFixed(2)}`,
  cuadroNitido: (sessionId: string, clipId: string, t: number, r: { x: number; y: number; ancho: number }) =>
    request<{ t: number }>(
      `/sessions/${sessionId}/clips/${clipId}/cuadro-nitido?t=${t}&x=${r.x}&y=${r.y}&ancho=${r.ancho}`,
    ),
  /** primero (CLIP-127): al inicio de la cola en todas las plataformas */
  approveClip: (sessionId: string, clipId: string, primero: boolean) =>
    request<ClipView>(`/sessions/${sessionId}/clips/${clipId}/approve`, { method: "POST", body: JSON.stringify({ primero }) }),
  editClip: (sessionId: string, clipId: string, body: EditClipBody) =>
    request<ClipView>(`/sessions/${sessionId}/clips/${clipId}/edit`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  registrarPublicado: (sessionId: string, clipId: string, url: string) =>
    request<ClipView>(`/sessions/${sessionId}/clips/${clipId}/publicado`, {
      method: "POST",
      body: JSON.stringify({ url }),
    }),
  discardClip: (sessionId: string, clipId: string, body: DiscardClipBody) =>
    request<{ ok: boolean }>(`/sessions/${sessionId}/clips/${clipId}/discard`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  getResumenPublicaciones: () => request<ResumenPublicaciones>("/publicaciones/resumen"),
  getPublicaciones: (plataforma: Plataforma, nicho?: string) =>
    request<Publicacion[]>(`/publicaciones${query({ plataforma, nicho })}`),
  getPublicacion: (id: number) => request<PublicacionDetalle>(`/publicaciones/${id}`),
  getRevisionesMotor: (plataforma: Plataforma, nicho: string) =>
    request<RevisionMotor[]>(`/publicaciones/revisiones${query({ plataforma, nicho })}`),
  moverPublicacion: (id: number, direccion: "arriba" | "abajo") =>
    request<PublicacionDetalle>(`/publicaciones/${id}/mover`, {
      method: "POST",
      body: JSON.stringify({ direccion }),
    }),
  priorizarPublicacion: (id: number, activa: boolean) =>
    request<PublicacionDetalle>(`/publicaciones/${id}/prioridad`, { method: "POST", body: JSON.stringify({ activa }) }),
  quitarPublicacion: (id: number) =>
    request<PublicacionDetalle>(`/publicaciones/${id}/quitar`, { method: "POST" }),
  reintentarPublicacion: (id: number) =>
    request<PublicacionDetalle>(`/publicaciones/${id}/reintentar`, { method: "POST" }),
  marcarRecibido: (id: number) =>
    request<PublicacionDetalle>(`/publicaciones/${id}/marcar-recibido`, { method: "POST" }),
  getRevisionTemas: (nicho: string) => request<RevisionTemas>(`/publicaciones/temas/${nicho}`),
  revisarTemas: (nicho: string) =>
    request<RevisionTemas>(`/publicaciones/temas/${nicho}/revisar`, { method: "POST" }),
  revisarAhora: () => request<{ ok: boolean }>("/publicaciones/acciones/revisar-ahora", { method: "POST" }),
  enviarAhora: (plataforma: Plataforma, nicho: string) =>
    request<PublicacionDetalle>("/publicaciones/acciones/enviar-ahora", {
      method: "POST",
      body: JSON.stringify({ nicho, plataforma }),
    }),
  conectarCuentaSimulada: (plataforma: Plataforma, nicho: string) =>
    request<CuentaPublicacion>("/publicaciones/cuentas/simulada", {
      method: "POST",
      body: JSON.stringify({ nicho, plataforma }),
    }),
  autorizarYouTube: (nicho: string) =>
    request<{ url: string }>(`/publicaciones/cuentas/youtube/autorizar${query({ nicho })}`),
  autorizarFacebook: (nicho: string) =>
    request<{ url: string }>(`/publicaciones/cuentas/facebook/autorizar${query({ nicho })}`),
  paginasFacebook: (clave: string) =>
    request<{ nicho: string; paginas: { id: string; nombre: string }[] }>(
      `/publicaciones/cuentas/facebook/paginas${query({ clave })}`,
    ),
  elegirPaginaFacebook: (clave: string, pagina_id: string) =>
    request<CuentaPublicacion>("/publicaciones/cuentas/facebook/elegir", {
      method: "POST",
      body: JSON.stringify({ clave, pagina_id }),
    }),
  autorizarTikTok: (nicho: string) =>
    request<{ url: string }>(`/publicaciones/cuentas/tiktok/autorizar${query({ nicho })}`),
  conectarTikTok: (nicho: string, url_pegada: string) =>
    request<CuentaPublicacion>("/publicaciones/cuentas/tiktok/conectar", {
      method: "POST",
      body: JSON.stringify({ nicho, url_pegada }),
    }),
  reanudarCuenta: (cuentaId: number) =>
    request<CuentaPublicacion>(`/publicaciones/cuentas/${cuentaId}/reanudar`, { method: "POST" }),
  // CLIP-95: horarios de publicación de una cuenta (cliente + plataforma), p. ej. "8,12,16,20"
  cambiarHorarios: (cuentaId: number, horarios: string) =>
    request<CuentaPublicacion>(`/publicaciones/cuentas/${cuentaId}/horarios`, {
      method: "POST",
      body: JSON.stringify({ horarios }),
    }),
  // CLIP-108: quién publica la cuenta: esta PC (local) o el servicio remoto
  cambiarEjecucion: (cuentaId: number, ejecucion: "local" | "remoto") =>
    request<CuentaPublicacion>(`/publicaciones/cuentas/${cuentaId}/ejecucion`, {
      method: "POST",
      body: JSON.stringify({ ejecucion }),
    }),
  // CLIP-102: tope opcional de envíos por día de una cuenta (null = sin tope)
  cambiarTope: (cuentaId: number, maxPorDia: number | null) =>
    request<CuentaPublicacion>(`/publicaciones/cuentas/${cuentaId}/tope`, {
      method: "POST",
      body: JSON.stringify({ max_por_dia: maxPorDia }),
    }),
};
