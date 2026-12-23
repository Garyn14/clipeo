import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useCliente, useClientes } from "../cliente";
import { PageHeader } from "../components/ui";
import { CUENTA_LABEL, EditorEjecucion, EditorHorarios, EditorTope, PLATAFORMAS, PLATAFORMA_UI } from "./Publicaciones";

// CLIP-148: lo que es propio de un cliente. Lo que comparten todos está en Configuración general.

/** Estas solo salen si la marca del cliente está activa (edicion_video/marca.py). */
const DE_MARCA = ["EDICION_TITULO_MARCA", "EDICION_MARCA_AGUA", "EDICION_PLACA_FINAL"];

export function AjustesCliente() {
  const queryClient = useQueryClient();
  const { nicho, ruta } = useCliente();
  const cliente = useClientes().find((c) => c.nicho === nicho);
  const resumen = useQuery({ queryKey: ["publicaciones-resumen"], queryFn: api.getResumenPublicaciones });
  const claveEdicion = ["edicion-cliente", nicho];
  const edicion = useQuery({ queryKey: claveEdicion, queryFn: () => api.getEdicionCliente(nicho!), enabled: !!nicho });
  const fijar = useMutation({
    mutationFn: ({ key, valor }: { key: string; valor: string }) => api.fijarEdicionCliente(nicho!, key, valor),
    onSuccess: (datos) => queryClient.setQueryData(claveEdicion, datos),
  });
  const refrescar = () => queryClient.invalidateQueries({ queryKey: ["publicaciones-resumen"] });
  const marca = cliente?.marca;
  const alta = useQuery({ queryKey: ["alta-cliente", nicho], queryFn: () => api.getAltaCliente(nicho!), enabled: !!nicho && !!cliente });
  const sinCuentas = resumen.data && !resumen.data.nichos.some((n) => n.nicho === nicho && n.cuenta);
  const faltaAlgo = alta.data && (!alta.data.canales || alta.data.perfil_basico || !alta.data.memoria || sinCuentas);

  return (
    <section className="panel form-config">
      <PageHeader
        seccion="Ajustes del cliente"
        titulo={cliente?.nombre ?? nicho}
        descripcion="Solo afecta a este cliente. Lo que comparten todos está en Configuración general."
      />

      {alta.data && faltaAlgo && (
        <fieldset className="config-seccion">
          <legend>Para completar el alta</legend>
          <ul className="ajuste-lista">
            {!alta.data.canales && (
              <li>
                <span>
                <Link to={ruta("/fuentes")}>Agregar sus canales</Link>, para encontrar videos. También puedes{" "}
                <Link to={ruta("/nueva")}>procesar un video suelto</Link>.
                </span>
              </li>
            )}
            {sinCuentas && (
              <li>
                <span>
                <Link to={ruta("/publicaciones")}>Conectar sus cuentas</Link>, para poder publicar.
                </span>
              </li>
            )}
            {(alta.data.perfil_basico || !alta.data.memoria) && (
              <li>
                <span>
                Pedirle a Claude que {alta.data.perfil_basico ? "complete su perfil y " : ""}estudie qué clips le funcionan. Mientras
                tanto, los clips se eligen con criterios generales.
                </span>
              </li>
            )}
          </ul>
        </fieldset>
      )}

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
          Vale para los próximos clips que se corten. <Link to="/configuracion">Cambiar el valor general</Link>
        </p>
        {edicion.isError && <p className="error">{(edicion.error as Error).message}</p>}
        {(edicion.data ?? []).map((h) => {
          const sinMarca = DE_MARCA.includes(h.key) && !marca?.activa;
          const general = h.opciones.find((o) => o.valor === h.general)?.etiqueta ?? h.general;
          return (
            <label key={h.key} className="ajuste-herramienta">
              {h.label}
              <select
                value={h.propio}
                disabled={sinMarca || fijar.isPending}
                onChange={(e) => fijar.mutate({ key: h.key, valor: e.target.value })}
              >
                <option value="">Igual que general ({general})</option>
                {h.opciones.map((o) => (
                  <option key={o.valor} value={o.valor}>
                    {o.etiqueta}
                  </option>
                ))}
              </select>
              <span className="hint">{sinMarca ? "No sale: este cliente no tiene la marca activa." : h.help}</span>
            </label>
          );
        })}
        {fijar.isError && <p className="error">{(fijar.error as Error).message}</p>}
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
