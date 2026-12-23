import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { EnvField } from "../api/types";
import { useCliente, useClientes } from "../cliente";
import { PageHeader } from "../components/ui";
import { CUENTA_LABEL, EditorEjecucion, EditorHorarios, EditorTope, PLATAFORMAS, PLATAFORMA_UI } from "./Publicaciones";

// CLIP-148: lo que es propio de un cliente. Lo que comparten todos está en Configuración general.

/** Estas solo salen si la marca del cliente está activa (edicion_video/marca.py). */
const DE_MARCA = ["EDICION_TITULO_MARCA", "EDICION_MARCA_AGUA", "EDICION_PLACA_FINAL"];

function valorVisible(f: EnvField): string {
  const opcion = f.opciones?.find((o) => o.valor === f.value) ?? f.opciones?.[0];
  return opcion?.etiqueta ?? f.value;
}

export function AjustesCliente() {
  const queryClient = useQueryClient();
  const { nicho, ruta } = useCliente();
  const cliente = useClientes().find((c) => c.nicho === nicho);
  const resumen = useQuery({ queryKey: ["publicaciones-resumen"], queryFn: api.getResumenPublicaciones });
  const env = useQuery({ queryKey: ["env"], queryFn: api.getEnvStatus });
  const refrescar = () => queryClient.invalidateQueries({ queryKey: ["publicaciones-resumen"] });
  const edicion = (env.data ?? []).filter((f) => f.seccion === "edicion");
  const marca = cliente?.marca;

  return (
    <section className="panel form-config">
      <PageHeader
        seccion="Ajustes del cliente"
        titulo={cliente?.nombre ?? nicho}
        descripcion="Solo afecta a este cliente. Lo que comparten todos está en Configuración general."
      />

      <fieldset className="config-seccion">
        <legend>Cuentas y horarios</legend>
        {resumen.isLoading && <p className="hint">Cargando...</p>}
        {resumen.isError && <p className="error">{(resumen.error as Error).message}</p>}
        {resumen.data &&
          PLATAFORMAS.map((p) => {
            const cuenta = resumen.data.nichos.find((n) => n.nicho === nicho && n.plataforma === p)?.cuenta;
            return (
              <div key={p} className="ajuste-cuenta">
                <div className="pub-cuenta-fila">
                  <strong>{PLATAFORMA_UI[p].nombre}</strong>
                  {cuenta ? (
                    <>
                      <span className={`pill pub-cuenta-${cuenta.estado}`}>{CUENTA_LABEL[cuenta.estado]}</span>
                      <span className="hint">{cuenta.nombre}</span>
                    </>
                  ) : (
                    <>
                      <span className="pill pill-muted">sin cuenta</span>
                      <Link to={ruta(`/publicaciones/${p}`)}>Conectar</Link>
                    </>
                  )}
                </div>
                {cuenta && (
                  <dl className="pub-datos">
                    <dt>Horarios</dt>
                    <dd>
                      <EditorHorarios cuentaId={cuenta.id} horarios={cuenta.horarios} onGuardado={refrescar} />
                    </dd>
                    <dt>Tope diario</dt>
                    <dd>
                      <EditorTope cuentaId={cuenta.id} maxPorDia={cuenta.max_por_dia} onGuardado={refrescar} />
                    </dd>
                    <dt>Publica</dt>
                    <dd>
                      <EditorEjecucion cuentaId={cuenta.id} ejecucion={cuenta.ejecucion} onGuardado={refrescar} />
                    </dd>
                  </dl>
                )}
              </div>
            );
          })}
      </fieldset>

      <fieldset className="config-seccion">
        <legend>Marca</legend>
        {marca ? (
          <div className="pub-cuenta-fila">
            <span className="ajuste-color" style={{ background: marca.color }} aria-hidden="true" />
            <strong>
              {marca.nombre} {marca.distintivo}
            </strong>
            <span className={`pill ${marca.activa ? "pill-ok" : "pill-muted"}`}>{marca.activa ? "activa" : "apagada"}</span>
          </div>
        ) : (
          <p className="hint">Este cliente todavía no tiene marca.</p>
        )}
      </fieldset>

      <fieldset className="config-seccion">
        <legend>Herramientas de edición</legend>
        <p className="config-seccion-desc">
          Usa los valores generales. <Link to="/configuracion">Cambiarlos para todos</Link>
        </p>
        <ul className="ajuste-lista">
          {edicion.map((f) => (
            <li key={f.key}>
              <span>{f.label}</span>
              <span className="hint">{DE_MARCA.includes(f.key) && !marca?.activa
                  ? "No sale: este cliente no tiene la marca activa"
                  : `${valorVisible(f)} · igual que general`}</span>
            </li>
          ))}
        </ul>
      </fieldset>

      <fieldset className="config-seccion">
        <legend>De dónde salen sus videos</legend>
        <ul className="ajuste-lista">
          <li>
            <Link to={ruta("/fuentes")}>Canales y palabras clave</Link>
          </li>
          <li>
            <Link to={ruta("/directos")}>Cuentas de directos vigiladas</Link>
          </li>
        </ul>
      </fieldset>
    </section>
  );
}
