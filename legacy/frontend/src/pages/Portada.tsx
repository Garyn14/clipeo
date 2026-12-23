import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { ClientePanel, Plataforma, ResumenNicho } from "../api/types";
import { useClientes } from "../cliente";
import { PageHeader } from "../components/ui";

// CLIP-147: entrada del panel. Un cuadro por cliente con lo que tiene pendiente. No es un control de acceso.

const PLATAFORMAS: [Plataforma, string][] = [
  ["tiktok", "TikTok"],
  ["youtube", "YouTube"],
  ["facebook", "Facebook"],
];

const plural = (n: number, uno: string, varios: string) => `${n} ${n === 1 ? uno : varios}`;

export function Portada() {
  const clientes = useClientes();
  const sesiones = useQuery({ queryKey: ["sessions"], queryFn: api.getSessions, refetchInterval: 15000 });
  const errores = useQuery({ queryKey: ["errores", "", "", null], queryFn: () => api.getErrores(), refetchInterval: 30000 });
  const directos = useQuery({ queryKey: ["directos"], queryFn: api.getDirectos, refetchInterval: 15000 });
  const cola = useQuery({ queryKey: ["publicaciones-resumen"], queryFn: api.getResumenPublicaciones, refetchInterval: 30000 });

  return (
    <section className="panel">
      <PageHeader titulo="Clientes" descripcion="Elige un cliente para ver solo lo suyo." />
      <div className="portada-clientes">
        {clientes.map((c) => {
          const propias = sesiones.data?.filter((s) => s.config === c.nicho);
          return (
            <Cuadro
              key={c.nicho}
              cliente={c}
              porRevisar={propias?.filter((s) => s.estado === "esperando_revision").length}
              corriendo={propias?.filter((s) => s.estado === "corriendo").length}
              errores={errores.data?.filter((e) => e.config === c.nicho).length}
              grabando={
                directos.data?.clientes
                  .find((d) => d.nicho === c.nicho)
                  ?.capturas.filter((cap) => cap.estado === "grabando").length ?? 0
              }
              plataformas={cola.data?.nichos.filter((n) => n.nicho === c.nicho)}
            />
          );
        })}
      </div>
      <div className="portada-generales">
        <Link to="/clientes/nuevo">
          <strong>Nuevo cliente</strong>
          <span>Crea su perfil para empezar a procesar sus videos</span>
        </Link>
        <Link to="/sesiones">
          <strong>Todos los clientes</strong>
          <span>Las mismas pantallas, sin filtrar</span>
        </Link>
        <Link to="/configuracion">
          <strong>Configuración general</strong>
          <span>Transcripción, IA y llaves que comparten todos</span>
        </Link>
      </div>
    </section>
  );
}

function Cuadro({
  cliente,
  porRevisar,
  corriendo,
  errores,
  grabando,
  plataformas,
}: {
  cliente: ClientePanel;
  porRevisar?: number;
  corriendo?: number;
  errores?: number;
  grabando: number;
  plataformas?: ResumenNicho[];
}) {
  return (
    <Link to={`/c/${encodeURIComponent(cliente.nicho)}/sesiones`} className="portada-cliente">
      <span className="portada-cabecera">
        <h2>{cliente.nombre}</h2>
        {grabando > 0 && <span className="pill pill-vivo">grabando</span>}
        {cliente.en_pausa && <span className="pill pill-muted">en pausa</span>}
      </span>
      <span className="portada-pendientes">
        <span>{porRevisar === undefined ? "…" : plural(porRevisar, "sesión por revisar", "sesiones por revisar")}</span>
        {!!corriendo && <span>{plural(corriendo, "sesión corriendo", "sesiones corriendo")}</span>}
        {!!errores && <span className="portada-error">{plural(errores, "paso con error", "pasos con error")}</span>}
      </span>
      <span className="portada-cola">
        {PLATAFORMAS.map(([p, nombre]) => {
          const r = plataformas?.find((n) => n.plataforma === p);
          const n = (r?.conteos.en_cola ?? 0) + (r?.conteos.encargada ?? 0);
          return (
            <span key={p}>
              {nombre}
              {!plataformas ? (
                <span className="hint">…</span>
              ) : !r?.cuenta ? (
                <span className="hint">sin cuenta</span>
              ) : (
                <span className={n === 0 && !cliente.en_pausa ? "portada-vacia" : ""}>
                  {n === 0 ? "cola vacía" : `${n} en cola`}
                  {n > 0 && r.dias_cola !== null && ` · ${r.dias_cola} d`}
                </span>
              )}
            </span>
          );
        })}
      </span>
    </Link>
  );
}
