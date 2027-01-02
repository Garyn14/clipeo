import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import { FotosClip } from "../components/FotosClip";
import { useCliente } from "../cliente";
import { PageHeader } from "../components/ui";
import type { ClipView, ImagenClip, ModoTitulo, MotivoDescarte } from "../api/types";
import { TIPO_MOMENTO_LABEL } from "../pasos";

// CLIP-157: razones de descarte con un clic
const MOTIVOS: [MotivoDescarte, string][] = [
  ["sin_contexto", "Sin contexto"],
  ["aburrido", "Aburrido"],
  ["repetido", "Repetido"],
  ["mal_cortado", "Mal cortado"],
  ["mal_titulo", "Mal título"],
  ["otro", "Otro"],
];

export function RevisionClips() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { ruta } = useCliente();

  const sessionQuery = useQuery({
    queryKey: ["session", sessionId],
    queryFn: () => api.getSession(sessionId!),
    enabled: !!sessionId,
  });

  const clipsQuery = useQuery({
    queryKey: ["clips", sessionId],
    queryFn: () => api.getClips(sessionId!),
    enabled: !!sessionId,
    // CLIP-183: el corte sigue en segundo plano; se mira cada 4 s hasta que termine
    refetchInterval: (q) => (q.state.data?.some((c) => c.recorte?.estado === "cortando") ? 4000 : false),
  });

  const finalizarMutation = useMutation({
    mutationFn: () => api.finalizarRevision(sessionId!),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["session", sessionId] });
      queryClient.invalidateQueries({ queryKey: ["sessions"] });
      navigate(ruta(`/sesiones/${sessionId}`));
    },
  });

  if (clipsQuery.isLoading) return <p className="hint">Cargando clips...</p>;
  if (clipsQuery.isError) return <p className="error">{(clipsQuery.error as Error).message}</p>;

  const canalId = sessionQuery.data?.config || undefined;
  const clips = clipsQuery.data ?? [];
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["clips", sessionId] });

  const aprobados = clips.filter((c) => c.listo_para_publicar && !c.descartado).length;
  const descartados = clips.filter((c) => c.descartado).length;
  const pendientes = clips.length - aprobados - descartados;
  const finalizada = sessionQuery.data?.pasos.fin.estado === "ok";

  return (
    <section className="panel">
      <p className="migas">
        <Link to={ruta(`/sesiones/${sessionId}`)}>← Detalle de la sesión</Link>
      </p>
      <PageHeader seccion="Producción · revisión" titulo="Revisión de clips" descripcion={<span className="mono">{sessionId}</span>} />

      <div className="barra-revision">
        <span className="pill pill-ok">{aprobados} aprobados</span>
        <span className="pill pill-muted">{descartados} descartados</span>
        <span className={`pill ${pendientes ? "pill-warn" : "pill-muted"}`}>{pendientes} sin decidir</span>
        {finalizada ? (
          <span className="pill pill-ok">Revisión finalizada</span>
        ) : (
          <button
            className="btn btn-primary"
            disabled={pendientes > 0 || finalizarMutation.isPending}
            title={pendientes ? "Aprueba o descarta cada clip antes de finalizar" : undefined}
            onClick={() => finalizarMutation.mutate()}
          >
            {finalizarMutation.isPending ? "Finalizando..." : "Finalizar revisión"}
          </button>
        )}
      </div>
      {finalizarMutation.isError && <p className="error">{(finalizarMutation.error as Error).message}</p>}

      {clips.length === 0 && (
        <p className="hint">Todavía no hay clips marcados para publicar en esta sesión.</p>
      )}

      <div className="grilla-clips">
        {clips.map((clip) => (
          <ClipCard
            key={clip.clip_id}
            clip={clip}
            sessionId={sessionId!}
            canalId={canalId}
            onChanged={invalidate}
          />
        ))}
      </div>
    </section>
  );
}

// CLIP-139: los modos con subtítulos animados no se ofrecen; si el clip trae uno, se deja como está.
const modoInicial = (estilo?: string): ModoTitulo | "" =>
  estilo === "fijo" || estilo === "fijo_inicial" || estilo === "sin_texto" ? estilo : estilo ? "" : "fijo";

function ClipCard({
  clip,
  sessionId,
  canalId,
  onChanged,
}: {
  clip: ClipView;
  sessionId: string;
  canalId: string | undefined;
  onChanged: () => void;
}) {
  const { ruta } = useCliente();
  const [editando, setEditando] = useState(false);
  const [l1, setL1] = useState(clip.texto_linea1);
  const [l2, setL2] = useState(clip.texto_linea2);
  const [inicio, setInicio] = useState(clip.rango_original.inicio ?? "");
  const [fin, setFin] = useState(clip.rango_original.fin ?? "");
  const [modoTitulo, setModoTitulo] = useState<ModoTitulo | "">(modoInicial(clip.estilo_texto));
  const [fotos, setFotos] = useState<ImagenClip[]>(clip.imagenes ?? []);
  const reproductor = useRef<HTMLVideoElement>(null);
  const [razon, setRazon] = useState("");
  const [link, setLink] = useState(clip.publicado?.tiktok?.url ?? "");

  const cortando = clip.recorte?.estado === "cortando";

  const tema = clip.juez?.del_momento;
  const [primero, setPrimero] = useState(Boolean(tema));   // CLIP-127: marcado si el juez vio un tema del momento

  const approveMutation = useMutation({
    mutationFn: () => api.approveClip(sessionId, clip.clip_id, primero),
    onSuccess: onChanged,
  });

  const editMutation = useMutation({
    mutationFn: () =>
      api.editClip(sessionId, clip.clip_id, {
        canal_id: canalId,
        texto_linea1: l1,
        texto_linea2: l2,
        inicio,
        fin,
        modo_titulo: modoTitulo || undefined,
        // CLIP-144: si no se tocaron, no se mandan
        imagenes: JSON.stringify(fotos) === JSON.stringify(clip.imagenes ?? []) ? undefined : fotos,
      }),
    onSuccess: () => {
      setEditando(false);
      onChanged();
    },
  });

  // CLIP-33: el link del video publicado enlaza el clip con su resultado real (etiqueta por audiencia)
  const publicadoMutation = useMutation({
    mutationFn: () => api.registrarPublicado(sessionId, clip.clip_id, link),
    onSuccess: onChanged,
  });

  const discardMutation = useMutation({
    mutationFn: (motivo: MotivoDescarte) =>
      api.discardClip(sessionId, clip.clip_id, { canal_id: canalId, razon: razon.trim() || undefined, motivo }),
    onSuccess: onChanged,
  });

  if (clip.descartado) {
    return (
      <article className="clip-card clip-descartado">
        <h3>
          {clip.clip_id} <span className="pill pill-muted">descartado</span>
        </h3>
        <p>{clip.texto_linea1} / {clip.texto_linea2}</p>
      </article>
    );
  }

  const scoreClase = clip.score >= 8 ? "score-alto" : clip.score >= 5 ? "score-medio" : "score-bajo";

  return (
    <article className="clip-card">
      <h3>
        <span>{clip.clip_id}</span>
        <span className={`score-badge ${scoreClase}`}>{clip.score}/10</span>
        {clip.listo_para_publicar && <span className="pill pill-ok">aprobado</span>}
        {cortando && <span className="pill pill-warn">re-cortando…</span>}
        {((clip.juez?.fuerza ?? 0) >= 7 || (clip.juez?.comercial ?? 0) >= 8) && (
          <span className="pill pill-ok" title="Viralidad 7+ o valor comercial 8+: revisar primero">⭐ prioridad</span>
        )}
        {tema && (
          <span className="pill pill-warn" title="Tema del momento: pierde valor si sale dentro de unas semanas">🔥 {tema}</span>
        )}
        {clip.logo_difuminado && (
          <span className="pill" title="La grabación traía el logo de otra app y se difuminó">logo difuminado</span>
        )}
        {clip.fuente?.tipo === "medios" && (
          <span className="pill" title={`Contenido de terceros (R-01) · sobre ${clip.fuente.sobre ?? "?"}`}>
            📺 medios · {clip.fuente.canal_origen ?? "canal desconocido"}
          </span>
        )}
      </h3>

      {(clip.control_calidad?.length ?? 0) > 0 && (
        <div className="hint" style={{ color: "#b45309" }} title="Control de calidad automático: revisar antes de aprobar">
          {clip.control_calidad!.map((h) => (
            <div key={h.codigo}>⚠ {h.detalle}</div>
          ))}
        </div>
      )}

      {cortando && (
        <div className="aviso-repetido" role="status">
          <strong>Re-cortando el video…</strong>
          <div>
            Suele tardar de 1 a 3 minutos y se actualiza solo. Mientras tanto puedes seguir con otros clips.
            {clip.recorte?.titulo?.some(Boolean) && <> Título nuevo: «{clip.recorte.titulo.filter(Boolean).join(" ")}».</>}
          </div>
        </div>
      )}
      {clip.recorte?.estado === "error" && <p className="error">{clip.recorte.error}</p>}

      <AvisoNombres clip={clip} />

      {(clip.parecidos?.length ?? 0) > 0 && (
        <div className="aviso-repetido" title="Parecido a un clip ya aprobado del mismo cliente: publicar dos veces el mismo momento hunde el alcance">
          <strong>Momento repetido</strong>
          {clip.parecidos!.map((p) => (
            <div key={`${p.session_id}/${p.clip_id}`}>
              Parecido a{" "}
              <Link to={ruta(`/sesiones/${p.session_id}/revision`)}>«{p.titulo}»</Link>{" "}
              <span className="hint">
                (aprobado el {new Date(p.fecha).toLocaleDateString("es-PE")} · {Math.round(p.similitud * 100)} %)
              </span>
            </div>
          ))}
        </div>
      )}

      {clip.tiene_video && (
        <video ref={reproductor} controls preload="metadata" src={api.clipVideoUrl(sessionId, clip.clip_id, clip.video_version)} />
      )}

      {!editando ? (
        <>
          <p className="texto-clip">
            {clip.texto_linea1}
            <br />
            {clip.texto_linea2}
          </p>
          <p className="rango">
            {clip.rango_original.inicio} → {clip.rango_original.fin} (
            {clip.rango_original.duracion_segundos}s)
          </p>
          <p className="hashtags">{clip.hashtags.map((h) => `#${h.replace(/^#/, "")}`).join(" ")}</p>

          {clip.juez && (
            <details className="por-que-juez" open>
              <summary>Por qué lo eligió el juez</summary>
              <p>
                <span className="pill">{TIPO_MOMENTO_LABEL[clip.juez.tipo ?? ""] ?? clip.juez.tipo}</span>
                {clip.juez.fuerza !== null && <span className="hint"> · viral {clip.juez.fuerza}/10</span>}
                {clip.juez.comercial != null && <span className="hint"> · comercial {clip.juez.comercial}/10</span>}
              </p>
              {clip.juez.en_juego && (
                <p>
                  <strong>En juego:</strong> {clip.juez.en_juego}
                </p>
              )}
              {clip.juez.parecidos && clip.juez.parecidos.length > 0 && (
                <p className="hint">Se parece a: «{clip.juez.parecidos[0]}»</p>
              )}
              {clip.juez.por_que && <p className="hint">{clip.juez.por_que}</p>}
            </details>
          )}

          {clip.listo_para_publicar && (
            <div className="link-publicado">
              <input
                type="url"
                placeholder="Link del video ya publicado en TikTok"
                value={link}
                onChange={(e) => setLink(e.target.value)}
              />
              <button
                className="btn btn-secondary"
                onClick={() => publicadoMutation.mutate()}
                disabled={!link.trim() || publicadoMutation.isPending}
              >
                {clip.publicado?.tiktok ? "Actualizar link" : "Guardar link"}
              </button>
              {clip.publicado?.tiktok && <span className="hint"> ✓ enlazado</span>}
              {publicadoMutation.isError && (
                <p className="hint">{(publicadoMutation.error as Error).message}</p>
              )}
            </div>
          )}

          <div className="acciones">
            <button
              className="btn btn-primary"
              onClick={() => approveMutation.mutate()}
              disabled={approveMutation.isPending || cortando}
            >
              Aprobar
            </button>
            <label className="publicar-primero" title="Entra al inicio de la cola en TikTok, YouTube y Facebook. Si no sale en 4 días, vuelve a su lugar.">
              <input type="checkbox" checked={primero} onChange={(e) => setPrimero(e.target.checked)} />
              Publicar primero
            </label>
            <button className="btn btn-secondary" onClick={() => setEditando(true)} disabled={cortando}>
              Editar
            </button>
            <details>
              <summary>Descartar</summary>
              <input
                type="text"
                placeholder="Comentario (opcional)"
                value={razon}
                onChange={(e) => setRazon(e.target.value)}
              />
              <p className="hint">Elige la razón y el clip se descarta:</p>
              <div className="motivos-descarte">
                {MOTIVOS.map(([motivo, nombre]) => (
                  <button
                    key={motivo}
                    className="btn btn-danger"
                    onClick={() => discardMutation.mutate(motivo)}
                    disabled={discardMutation.isPending || cortando}
                  >
                    {nombre}
                  </button>
                ))}
              </div>
            </details>
          </div>
        </>
      ) : (
        <form
          className="form-edicion"
          onSubmit={(e) => {
            e.preventDefault();
            editMutation.mutate();
          }}
        >
          <label>
            Línea 1
            <input value={l1} onChange={(e) => setL1(e.target.value)} />
          </label>
          <label>
            Línea 2
            <input value={l2} onChange={(e) => setL2(e.target.value)} />
          </label>
          <label>
            Mostrar el título
            <select value={modoTitulo} onChange={(e) => setModoTitulo(e.target.value as ModoTitulo | "")}>
              {modoTitulo === "" && <option value="">Como está (con subtítulos animados)</option>}
              <option value="fijo">Todo el clip</option>
              <option value="fijo_inicial">Solo al inicio</option>
              <option value="sin_texto">Sin título</option>
            </select>
          </label>
          <label>
            Inicio (HH:MM:SS)
            <input value={inicio} onChange={(e) => setInicio(e.target.value)} />
          </label>
          <label>
            Fin (HH:MM:SS)
            <input value={fin} onChange={(e) => setFin(e.target.value)} />
          </label>
          <FotosClip
            sessionId={sessionId}
            clipId={clip.clip_id}
            fotos={fotos}
            onChange={setFotos}
            segundoDelClip={() => reproductor.current?.currentTime ?? 0}
          />
          <div className="acciones">
            <button type="submit" className="btn btn-primary" disabled={editMutation.isPending}>
              {editMutation.isPending ? "Guardando..." : "Guardar y re-cortar"}
            </button>
            <button type="button" className="btn btn-secondary" onClick={() => setEditando(false)}>
              Cancelar
            </button>
          </div>
        </form>
      )}

      {(approveMutation.isError || editMutation.isError || discardMutation.isError) && (
        <p className="error">
          {(
            (approveMutation.error ?? editMutation.error ?? discardMutation.error) as Error
          )?.message}
        </p>
      )}
    </article>
  );
}

/** CLIP-166: nombres del título sin una frase que los pruebe, y descripciones que aún dicen un nombre ya corregido. */
function AvisoNombres({ clip }: { clip: ClipView }) {
  const personas = clip.juez?.personas;
  const dudosos = personas?.detalle.filter((p) => !p.confirmado) ?? [];
  const titulo = `${clip.texto_linea1} ${clip.texto_linea2}`.toLowerCase();
  const enTitulo = dudosos.filter((p) => titulo.includes(p.nombre.toLowerCase()));
  const pendientes = clip.nombres_pendientes ?? [];
  if (enTitulo.length === 0 && pendientes.length === 0 && !personas?.titulo_con_nombre) return null;
  return (
    <div className="aviso-repetido">
      {enTitulo.length > 0 && (
        <div>
          <strong>Nombre por confirmar: {enTitulo.map((p) => p.nombre).join(", ")}.</strong>{" "}
          {enTitulo.every((p) => p.prueba.startsWith("por el contexto"))
            ? `Deducido ${enTitulo.map((p) => p.prueba).join("; ")}.`
            : enTitulo.every((p) => p.prueba)
              ? "Lo nombran en el clip, pero no está claro que sea quien sale."
              : "En el clip nadie lo nombra; revisa que sea esa persona."}
        </div>
      )}
      {enTitulo.length === 0 && personas?.titulo_con_nombre && (
        <div>
          <strong>Sin nombre por falta de prueba.</strong> Con nombre sería: «{personas.titulo_con_nombre}». Si es
          correcto, ponlo con Editar.
        </div>
      )}
      {pendientes.length > 0 && (
        <div>
          <strong>La descripción todavía nombra a {pendientes.join(", ")}.</strong> Cambia solo el nombre en el título
          para que se corrija sola.
        </div>
      )}
    </div>
  );
}
