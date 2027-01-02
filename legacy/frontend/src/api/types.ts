export interface Canal {
  canal_id: string;
  descripcion: string;
  sistema: "v1" | "v1-ecosistema" | "v2";
}

/** CLIP-147: cliente de la portada, con su marca */
export interface ClientePanel {
  nicho: string;
  nombre: string;
  en_pausa: boolean;
  marca: { nombre: string; distintivo: string; color: string; activa: boolean } | null;
}

/** CLIP-152: datos del formulario "Nuevo cliente" */
export interface NuevoClienteBody {
  nombre: string;
  descripcion: string;
  venta: string;
  palabras_clave: string[];
  reglas: string;
  tiktok: string;
}

/** CLIP-152: lo que falta para completar el alta */
export interface AltaCliente {
  canales: number;
  perfil_basico: boolean;
  memoria: boolean;
}

// ── Pasos (círculos) ────────────────────────────────────────

export type NombrePasoSesion = "descarga" | "plan" | "revision" | "fin";
export type NombrePasoChunk = "transcripcion" | "agente0" | "agente1" | "agente2" | "agente3" | "juez" | "corte";
export type NombrePaso = NombrePasoSesion | NombrePasoChunk;

export type EstadoPaso =
  | "pendiente"
  | "corriendo"
  | "ok"
  | "omitido"
  | "error"
  | "esperando"
  | "interrumpido";

export interface ErrorPaso {
  tipo: string;
  mensaje: string;
  reintentable: boolean;
  detalle: string;
  fecha: string | null;
}

export type ResultadoIntento = "corriendo" | "ok" | "omitido" | "error" | "interrumpido";

/** Un intento de correr el paso (core/pasos.py). */
export interface IntentoPaso {
  tipo: "intento";
  n: number;
  /** inicial: primer intento · automatico: tras una espera · relanzado: corrida nueva (reintento manual o reanudación) */
  origen: "inicial" | "automatico" | "relanzado";
  espera_previa_s: number | null;
  inicio: string;
  fin: string | null;
  duracion_s: number | null;
  resultado: ResultadoIntento;
  error: Omit<ErrorPaso, "detalle"> | null;
  /** Rango [desde, hasta] de números de llamada a Claude hechas en este intento */
  llamadas: [number, number] | null;
}

/** El paso volvió a pendiente por un "Reintentar desde <desde>". */
export interface ReinicioPaso {
  tipo: "reinicio";
  fecha: string;
  desde: NombrePaso;
  chunk: string | null;
}

export type EventoHistorial = IntentoPaso | ReinicioPaso;

export interface Paso {
  estado: EstadoPaso;
  inicio: string | null;
  fin: string | null;
  duracion_s: number | null;
  intentos: number;
  error: ErrorPaso | null;
  salidas: string[];
  nota: string | null;
  ia: { llamadas: number; errores: number; trazas: string } | null;
  /** Ausente en sesiones anteriores al historial de intentos */
  historial?: EventoHistorial[];
  /** Tareas internas del paso (hoy solo la Descarga); se reinician en cada intento */
  subpasos?: Subpaso[];
}

export interface ProgresoSubpaso {
  pct: number | null;
  bytes?: number | null;
  total?: number | null;
  velocidad?: number | null;
  eta_s?: number | null;
  pista?: number | null;
  pistas?: number | null;
}

export interface Subpaso {
  id: string;
  label: string;
  estado: "pendiente" | "corriendo" | "ok" | "error";
  detalle: string | null;
  progreso: ProgresoSubpaso | null;
}

/** Lo esencial del video de la sesión, leído al empezar la descarga */
export interface VideoSesion {
  titulo: string;
  canal: string;
  duracion_s: number | null;
  miniatura: string | null;
}

export interface ChunkEstado {
  inicio_segundos: number;
  fin_segundos: number;
  inicio_ts: string;
  fin_ts: string;
  estado: "pendiente" | "completado" | "fallido";
  error?: string;
  pasos: Record<NombrePasoChunk, Paso>;
}

// ── Sesiones ────────────────────────────────────────────────

export type EstadoSesion =
  | "corriendo"
  | "error"
  | "esperando_revision"
  | "finalizado"
  | "incompleto"
  | "sin_procesar";

export interface PasoActual {
  chunk: string | null;
  paso: NombrePaso;
  estado: EstadoPaso;
}

export interface SessionSummary {
  session_id: string;
  url: string;
  config: string;
  modo: string;
  creado: string | null;
  video?: VideoSesion | null;
  estado: EstadoSesion;
  paso_actual: PasoActual | null;
  run_activo: string | null;
  lead_time_s: number | null;
  chunks_total: number;
  chunks_completados: number;
  chunks_fallidos: number;
  tiene_contenido_final: boolean;
  clips_a_publicar: number;
}

export interface SessionDetail extends SessionSummary {
  pasos: Record<NombrePasoSesion, Paso>;
  chunks: Record<string, ChunkEstado>;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  contenido: any[];
}

export interface LlamadaIA {
  n: number;
  request: { modelo: string | null; system: string; mensajes: string };
  response: {
    texto: string;
    duracion_s: number | null;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    meta: Record<string, any> | null;
  } | null;
  error: { tipo: string; mensaje: string; duracion_s: number } | null;
}

export interface DetallePaso extends Omit<Paso, "salidas"> {
  session_id: string;
  chunk: string | null;
  paso: NombrePaso;
  salidas: { ruta: string; existe: boolean; bytes: number | null }[];
  llamadas: LlamadaIA[];
  run_activo: boolean;
  /** Solo en el paso "juez": veredicto por candidato (juez.json) */
  decisiones?: DecisionJuez[];
}

export interface DecisionJuez {
  n: number;
  inicio: string | null;
  fin: string | null;
  publicar: boolean;
  linea1: string | null;
  linea2: string | null;
  tipo: string | null;
  en_juego: string | null;
  parecidos: string[] | null;
  fuerza: number | null;
  por_que: string | null;
}

export interface ErrorFila {
  session_id: string;
  config: string;
  chunk: string | null;
  paso: NombrePaso;
  tipo: string;
  mensaje: string;
  reintentable: boolean;
  fecha: string | null;
  intentos: number;
  run_activo: boolean;
}

export interface ReintentoLoteResultado {
  session_id: string;
  paso: NombrePaso;
  run_id?: string;
  error?: string;
}

// ── Corridas ────────────────────────────────────────────────

export type RunEstado = "corriendo" | "completado" | "fallido" | "terminado";

export interface RunLaunchBody {
  modo: "video" | "test";
  url_o_path: string;
  canal_id?: string;
}

export interface RunStatus {
  run_id: string;
  estado: RunEstado;
  session_id: string | null;
  accion: string;
  inicio: string | null;
  tail_log: string;
}

// ── Clips ───────────────────────────────────────────────────

export interface RangoOriginal {
  inicio?: string;
  fin?: string;
  duracion_segundos?: number;
}

export interface JuezClip {
  tipo: string | null;
  en_juego: string | null;
  parecidos: string[] | null;
  fuerza: number | null;
  comercial?: number | null;   // CLIP-68: valor comercial según el objetivo del cliente
  por_que: string | null;
  del_momento?: string | null;   // CLIP-127: tema que pierde valor si no sale pronto
  personas?: PersonasTitulo | null;   // CLIP-166
}

/** CLIP-166: en qué se apoya cada nombre del título */
export interface PersonasTitulo {
  detalle: { nombre: string; confirmado: boolean; prueba: string }[];
  /** El título que traía el nombre sin prueba (salió con el rol) */
  titulo_con_nombre?: string;
}

// CLIP-82: clip ya aprobado del mismo cliente que repite este momento
export interface ClipParecido {
  session_id: string;
  clip_id: string;
  titulo: string;
  fecha: string;
  similitud: number;
}

/** CLIP-139: título todo el clip, solo al inicio, o sin título */
export type ModoTitulo = "fijo" | "fijo_inicial" | "sin_texto";

export interface ClipView {
  clip_id: string;
  /** CLIP-82: aprobados parecidos (solo aviso) */
  parecidos?: ClipParecido[];
  score: number;
  texto_linea1: string;
  texto_linea2: string;
  estilo_texto?: string;
  /** V3: herramientas de marca que llevó el corte */
  herramientas?: string[];
  /** CLIP-144: fotos abajo elegidas por el operador */
  imagenes?: ImagenClip[];
  hashtags: string[];
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  publicacion: Record<string, any>;
  rango_original: RangoOriginal;
  /** Veredicto del juez (null en clips anteriores al juez) */
  juez?: JuezClip | null;
  /** CLIP-166: nombres quitados del título que siguen en la descripción */
  nombres_pendientes?: string[];
  descartado: boolean;
  tiene_video: boolean;
  listo_para_publicar: boolean;
  /** CLIP-33: link del video ya publicado, por plataforma */
  publicado?: Record<string, { url: string; video_id: string }>;
  /** CLIP-27: de dónde viene el video (null en streams del cliente) */
  fuente?: FuenteClip | null;
  /** CLIP-51/52: avisos del control de calidad (vacío si está todo bien) */
  control_calidad?: { codigo: string; detalle: string }[];
  /** CLIP-145: se difuminó el logo de otra app */
  logo_difuminado?: boolean;
  /** CLIP-183: re-corte en marcha o fallido tras una edición */
  recorte?: { estado: "cortando" | "error"; titulo?: string[]; error?: string } | null;
  /** Cambia cuando se vuelve a cortar: sin esto el reproductor sigue mostrando el video viejo */
  video_version?: number;
}

export interface FuenteClip {
  tipo: string;
  sobre?: string | null;
  canal_origen?: string | null;
  url?: string | null;
}

export interface EditClipBody {
  canal_id?: string;
  texto_linea1?: string;
  texto_linea2?: string;
  inicio?: string;
  fin?: string;
  modo_titulo?: ModoTitulo;
  /** Sin el campo no se tocan; [] las quita */
  imagenes?: ImagenClip[];
}

/** CLIP-144: foto abajo. Tiempos en segundos del video de la sesión; desde y hasta en null = todo el clip */
export interface ImagenClip {
  t: number;
  /** Fracciones del cuadro; el alto sale de la proporción del panel */
  recorte: { x: number; y: number; ancho: number };
  desde: number | null;
  hasta: number | null;
}

export interface InfoImagen {
  disponible: boolean;
  motivo: string | null;
  ancho: number;
  alto: number;
  duracion_video: number | null;
  /** Partes del video que suenan en el clip, en orden */
  tramos: [number, number][];
  max_fotos: number;
  proporcion: number;
}

export interface DiscardClipBody {
  canal_id?: string;
  razon?: string;
  motivo?: MotivoDescarte;
}

// CLIP-157: mismas claves que comun.MOTIVOS_DESCARTE
export type MotivoDescarte = "sin_contexto" | "aburrido" | "repetido" | "mal_cortado" | "mal_titulo" | "otro";

export interface MedicionNegocio {
  revisado: string | null;
  ultima_medicion: string | null;
  pendientes: number;
  medidos: Record<"2" | "7", number>;
  avisos: string[];
}

// ── Publicaciones (colas de TikTok y YouTube) ────────────────

export type Plataforma = "tiktok" | "youtube" | "facebook";

export type EstadoPublicacion =
  | "en_cola"
  | "encargada" // CLIP-108: encargada al servicio remoto (sale a su hora aunque la PC esté apagada)
  | "enviando"
  | "en_bandeja"
  | "sin_confirmar"
  | "error"
  | "cancelado";

export type EstadoCuenta = "conectada" | "pausada" | "requiere_reconexion";

export interface CuentaPublicacion {
  id: number;
  plataforma: Plataforma;
  nicho: string;
  modo: "real" | "simulado";
  nombre: string | null;
  estado: EstadoCuenta;
  motivo: string | null;
  pausada_hasta: string | null;
  access_vence: string | null;
  refresh_vence: string | null;
  horarios: string;
  max_por_dia: number | null; // CLIP-102: tope de envíos por día (null = sin tope)
  ejecucion: "local" | "remoto"; // CLIP-108: quién publica la cuenta (esta PC o el servicio remoto)
  creada: string;
  actualizada: string;
}

export interface RevisionMotor {
  id: number;
  plataforma: Plataforma;
  nicho: string;
  desde: string;
  hasta: string;
  veces: number;
  decision: string;
  envio: number;
}

export interface ProximoEnvio {
  id: number;
  clip_id: string;
  titulo: string | null;
  /** Hora en que sale (revisión del reloj), según las reglas del motor */
  sale: string;
  /** Horario de la grilla que cubre */
  horario: string;
}

export interface ResumenNicho {
  plataforma: Plataforma;
  nicho: string;
  /** CLIP-85: nombre visible del cliente */
  cliente: string;
  cuenta: CuentaPublicacion | null;
  proximo_envio: ProximoEnvio | null;
  /** Por qué no hay estimación (sin cuenta, reconectar) */
  proximo_envio_motivo: string | null;
  /** Con la cola vacía: cuándo saldría un clip aprobado ahora */
  siguiente_libre: string | null;
  proximo_horario: string | null;
  conteos: Partial<Record<EstadoPublicacion, number>>;
  dias_cola: number | null;
  ultima_revision: RevisionMotor | null;
  alertas: { nivel: "warn" | "error"; texto: string }[];
}

export interface ResumenPublicaciones {
  ahora: string;
  intervalo_s: number;
  nichos: ResumenNicho[];
}

/** CLIP-160: última revisión diaria de la cola de un cliente */
export interface RevisionTemas {
  en_curso: boolean;
  revisada_en?: string;
  clips?: number;
  adelantados?: { titulo: string | null; tema: string; hasta: string }[];
  error?: string | null;
}

export interface Publicacion {
  id: number;
  plataforma: Plataforma;
  session_id: string;
  clip_id: string;
  nicho: string;
  ruta_video: string;
  titulo: string | null;
  /** TikTok: descripción + # para pegar al activar el borrador. YouTube: título/descripción/tags enviados.
   *  null: clip sin copy */
  texto: string | null;
  /** YouTube: JSON {titulo, descripcion, tags} que va por la API */
  metadatos: string | null;
  orden: number;
  /** CLIP-127: va primero en la cola hasta esta hora (null: orden normal) */
  prioridad_hasta?: string | null;
  /** CLIP-160: el tema por el que lo adelantó la revisión diaria */
  prioridad_motivo?: string | null;
  estado: EstadoPublicacion;
  slot: string | null;
  publish_id: string | null;
  subida_completa: number;
  intentos: number;
  error_codigo: string | null;
  error_mensaje: string | null;
  encolada_en: string;
  enviada_en: string | null;
  confirmada_en: string | null;
  actualizada_en: string;
  /** CLIP-108: id del encargo en el servicio remoto (queda al publicarse desde allí) */
  remoto_id: string | null;
  remoto_hora: string | null;
  remoto_pendiente: number;
  /** Solo en cola: cuándo sale y qué horario cubre (estimación con las reglas del motor) */
  sale_aprox?: string | null;
  horario_estimado?: string | null;
}

export interface EventoPublicacion {
  ts: string;
  tipo: string;
  mensaje: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  detalle: Record<string, any> | null;
}

export interface PublicacionDetalle extends Publicacion {
  eventos: EventoPublicacion[];
}

/** CLIP-149: herramienta de edición de un cliente. propio "" = igual que general */
export interface EdicionCliente {
  key: string;
  label: string;
  help: string;
  opciones: { valor: string; etiqueta: string }[];
  general: string;
  propio: string;
}

export interface EnvField {
  key: string;
  label: string;
  help: string;
  secret: boolean;
  /** CLIP-83: sección de la página y si va plegado en "Avanzado". */
  seccion: string;
  avanzado: boolean;
  is_set: boolean;
  value: string;
  masked_value: string;
  /** Si trae opciones, se muestra como selector (p. ej. el motor de transcripción). */
  opciones?: { valor: string; etiqueta: string }[];
}

// ── CLIP-83: cuenta de Claude por perfiles ──
export interface PerfilClaude {
  /** "" = sesión por defecto de la máquina. */
  nombre: string;
  sesion: boolean;
  cuenta?: string;
  plan?: string;
  metodo?: string;
  error?: string;
  comando_login: string;
}

export interface CuentaClaude {
  activo: string;
  activo_existe: boolean;
  carpeta: string;
  perfiles: PerfilClaude[];
}

// ── S14: fuentes estáticas por nicho ──
export interface CanalFuente {
  nombre: string;
  plataforma: string;
  url: string;
  rol: "propio" | "medios";
  activo?: boolean;
  ultima_revision?: string | null;
  aportes?: { nuevo?: number; procesado?: number; descartado?: number; error?: number };
}

// CLIP-66/67: tipos de fuente desacoplados
export interface TipoFuente {
  clave: string;
  nombre: string;
  implementado: boolean;
  automatico: boolean;
  pide: string;
  roles?: string[];   // CLIP-70: roles que admite (Kick: solo "propio")
}

export interface VistaPreviaCanal {
  nombre: string;
  url: string;
  plataforma: string;
  videos: { id: string; titulo: string; url?: string; publicado?: string | null }[];
}

export interface ResultadoLink {
  link: string;
  ok: boolean;
  motivo?: string;
  id?: string;
  titulo?: string;
}

export interface SugerenciaCanal {
  canal: string;
  apariciones: number;
  url: string;
}

export interface VideoFuente {
  id: string;
  url?: string;
  titulo?: string;
  canal?: string;
  rol?: string;
  publicado?: string | null;
  detectado?: string;
  estado: string;
  motivo?: string;
  sesion?: string;
  plataforma?: string;                // CLIP-72: YouTube, Kick… o el dominio del sitio (deducida del link)
  duracion?: string | null;           // CLIP-107: "1h 10m", "25m 4s", "30s"; null si la fuente no la da
  hay_que_subir?: boolean;            // CLIP-180: no se puede descargar desde aquí; el operador sube el archivo
}

export interface ClienteFuentes {
  nicho: string;
  cliente: string;
  canales: number;
  candidatos: number;
}

export interface FuentesNicho {
  nicho: string;
  cliente: string;
  activo: boolean;
  ventana_inicial_dias: number;
  canales: CanalFuente[];
  palabras_clave: string[];
  sugerencias: SugerenciaCanal[];
  candidatos: VideoFuente[];
  anteriores: VideoFuente[];          // CLIP-71: pendientes de búsquedas anteriores o de canales quitados
  ultima_busqueda: { fecha: string; dias?: number; ultimos?: number } | null;
  historial: VideoFuente[];
  colab: { vivo: boolean; motivo: string; motor?: "colab" | "groq"; respaldo?: "colab" | "groq" | null };   // CLIP-130: estado del motor elegido
}

export interface ResumenEjecucion {
  activo: boolean;
  canales: { canal: string; nuevos: number; descartados: number; error?: string }[];
  dias?: number;
  ultimos?: number;
}

// S17 · Negocio (CLIP-73/74)
export interface ResumenNegocio {
  videos: number;
  vistas: number;
  interacciones: number;
  tasa_interaccion: number | null;
  mediana_vistas: number | null;
}

export interface ResumenConVariacion extends ResumenNegocio {
  anterior: ResumenNegocio;
  variacion: Partial<Record<"videos" | "vistas" | "interacciones" | "mediana_vistas", number | null>>;
}

export interface VideoNegocio {
  plataforma: string;
  url: string;
  titulo: string;
  publicado: string | null;
  vistas: number;
  likes: number | null;
  comentarios: number | null;
  compartidos: number | null;
  clipeo: boolean;
  origen?: string;
  tipo?: string;
}

export interface SenalNegocio {
  clave: string;
  nivel: "alerta" | "positiva" | "info";
  texto: string;
}

export interface LecturaNegocio {
  parrafo: string;
  senales: SenalNegocio[];
  aviso: string | null;
}

export interface GrupoNegocio extends ResumenNegocio {
  grupo: string;
}

export interface ReporteNegocio {
  nicho: string;
  cliente: string;
  foto: string | null;
  mes?: string;
  mes_anterior?: string;
  meses?: string[];
  avisos?: string[];
  resumen?: ResumenConVariacion;
  por_cuenta?: (ResumenConVariacion & { plataforma: string; cuenta: string; url: string; error?: string | null; total_videos: number })[];
  top?: VideoNegocio[];
  bottom?: VideoNegocio[];
  por_origen?: GrupoNegocio[];
  por_tipo?: GrupoNegocio[];
  clipeo_vs_resto?: GrupoNegocio[];
  produccion?: { revisados: number; aprobados: number; enviados: Record<string, number> } | null;
  evolucion?: (ResumenNegocio & { mes: string })[];
  seguidores?: null;
  lectura?: LecturaNegocio;           // CLIP-76
}

export interface FilaNegocioGlobal {
  nicho: string;
  cliente: string;
  foto: string | null;
  mes?: string;
  cuentas?: number;
  resumen?: ResumenConVariacion;
  senal?: SenalNegocio | null;        // CLIP-76: señal principal del mes
  aviso?: string | null;
}

// ── CLIP-84: estado de la operación (pie de la barra lateral) ──
export interface EstadoOperacion {
  colab: { vivo: boolean; motivo: string };
  transcripcion?: { motor: "colab" | "groq"; listo: boolean; motivo: string; respaldo?: "colab" | "groq" | null };   // CLIP-130, CLIP-163
  claude: { perfil: string; cuenta: string; sesion: boolean; plan: string };
  errores: number;
}

// ── CLIP-90: directos en vivo (épica L1) ──
export interface ChequeoDirecto {
  ts: string;
  /** null = no concluyente (bloqueo o error): nunca se toma como "no en vivo" */
  en_vivo: boolean | null;
  detalle: string;
}

export interface TrozoDirecto {
  id: string;
  archivo: string;
  inicio: string;
  fin: string;
  bytes: number;
  estado: "listo" | "parcial";
  sesion: string | null;
  omitido?: string | null;
  // CLIP-162
  /** estado de la sesión del pipeline; "borrada" si ya no existe */
  sesion_estado: string | null;
  clips: number | null;
  hay_video: boolean;
  /** el operador lo puede mandar a procesar */
  procesable: boolean;
  en_espera: boolean;
}

export type SituacionDirecto = "grabando" | "procesando" | "en_espera" | "fallo" | "por_procesar" | "listo" | "vacia";

export type EstadoCaptura = "grabando" | "terminado" | "detenido" | "sin_directo" | "error" | "interrumpido";

export interface CapturaDirecto {
  carpeta: string;
  nicho: string;
  plataforma: string;
  usuario: string;
  url: string;
  estado: EstadoCaptura;
  inicio: string;
  fin: string | null;
  motivo: string;
  trozo_min: number;
  trozos: TrozoDirecto[];
  /** CLIP-156: "nube" = la grabó AWS; no se procesa sola, la pide el operador */
  origen?: "nube";
  proceso_pedido?: boolean;
  situacion: SituacionDirecto;
}

export type ModoGrabacion = "auto" | "pc" | "nube";

export interface ConfigNube {
  modo: ModoGrabacion;
  dia_h: number;
  mes_h: number;
  total_h: number;
  total_gb: number;
}

export interface EstadoNube extends ConfigNube {
  disponible: boolean;
  consultado: string | null;
  error: string | null;
  /** "tiktok:usuario" de lo que la nube graba ahora */
  activas: string[];
  consumo: { total_h: number; total_gb: number; cuentas: Record<string, { dia_h: number; mes_h: number }> } | null;
  descargando: string | null;
  /** CLIP-162: lo que se está descargando ya bajó y se está uniendo */
  uniendo?: boolean;
  pendientes: { captura: string; nicho: string; usuario: string; estado: string; inicio?: string; error?: string | null }[];
}

export interface CuentaDirecto {
  plataforma: string;
  usuario: string;
  activo: boolean;
  trozo_min: number;
  procesar: boolean;
  chequeo: ChequeoDirecto | null;
  grabando: CapturaDirecto | null;
  /** CLIP-92: el operador detuvo la grabación; no se regraba hasta que termine ese live */
  detenida_desde?: string | null;
}

export interface ClienteDirectos {
  nicho: string;
  cliente: string;
  cuentas: CuentaDirecto[];
  capturas: CapturaDirecto[];
}

export interface ResumenDirectos {
  plataformas: { clave: string; nombre: string; disponible: boolean }[];
  vigilante: { activo: boolean; intervalo_s: number; ultima_vuelta: { inicio: string | null; fin: string | null; resumen: string } };
  /** falta si el backend todavía no se reinició con CLIP-156 */
  nube?: EstadoNube;
  clientes: ClienteDirectos[];
}

/** CLIP-172 */
export interface EstadoAcceso {
  dentro: boolean;
  configurado: boolean;
  usuario: string | null;
}
