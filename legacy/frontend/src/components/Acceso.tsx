import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { api, EVENTO_SIN_SESION } from "../api/client";

const CLAVE_ESTADO = ["acceso"];

/** CLIP-172: el panel no se dibuja (ni pide datos) hasta saber que se puede entrar. */
export function Acceso({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const estado = useQuery({ queryKey: CLAVE_ESTADO, queryFn: api.getAcceso, staleTime: Infinity });

  // La sesión venció o se cerró en otra pestaña: cualquier pantalla recibe un 401 y volvemos a la entrada.
  useEffect(() => {
    const volver = () => void qc.invalidateQueries({ queryKey: CLAVE_ESTADO });
    window.addEventListener(EVENTO_SIN_SESION, volver);
    return () => window.removeEventListener(EVENTO_SIN_SESION, volver);
  }, [qc]);

  if (estado.data?.dentro) return children;
  if (estado.isPending) return null;
  return (
    <main className="entrada">
      <div className="entrada-caja">
        <div className="marca">
          <span className="marca-punto" aria-hidden="true" />
          <span className="marca-nombre">
            Idea Millonaria
            <span className="marca-sub">clipeo · panel</span>
          </span>
        </div>
        {!estado.data ? (
          <>
            <p role="alert">No se pudo conectar con Clipeo. Comprueba que esté levantado.</p>
            <button className="btn-primary" onClick={() => void estado.refetch()} disabled={estado.isFetching}>
              {estado.isFetching ? "Conectando…" : "Reintentar"}
            </button>
          </>
        ) : estado.data.configurado ? (
          <Formulario />
        ) : (
          <p role="alert">
            El panel todavía no tiene contraseña. Elígela en la máquina donde corre Clipeo con{" "}
            <code>python -m herramientas.acceso</code> y recarga esta página.
          </p>
        )}
      </div>
    </main>
  );
}

function Formulario() {
  const qc = useQueryClient();
  const [usuario, setUsuario] = useState("");
  const [clave, setClave] = useState("");
  const entrar = useMutation({
    mutationFn: () => api.entrar({ usuario, clave }),
    onSuccess: () => qc.invalidateQueries({ queryKey: CLAVE_ESTADO }),
    onError: () => setClave(""),
  });
  const enviar = (e: FormEvent) => {
    e.preventDefault();
    if (!entrar.isPending) entrar.mutate();
  };
  return (
    <form onSubmit={enviar}>
      <label>
        Usuario
        <input name="username" autoComplete="username" autoCapitalize="none" autoFocus required value={usuario}
          onChange={(e) => setUsuario(e.target.value)} />
      </label>
      <label>
        Contraseña
        <input name="password" type="password" autoComplete="current-password" required value={clave}
          onChange={(e) => setClave(e.target.value)} />
      </label>
      {entrar.error && <p className="entrada-error" role="alert">{entrar.error.message}</p>}
      <button className="btn-primary" type="submit" disabled={entrar.isPending}>
        {entrar.isPending ? "Entrando…" : "Entrar"}
      </button>
    </form>
  );
}

/** Pie de la barra lateral. No aparece en la PC mientras no haya contraseña. */
export function CerrarSesion() {
  const qc = useQueryClient();
  const estado = useQuery({ queryKey: CLAVE_ESTADO, queryFn: api.getAcceso, staleTime: Infinity });
  const salir = useMutation({
    mutationFn: api.salir,
    onSuccess: () => {
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== CLAVE_ESTADO[0] });   // nada de lo visto queda en memoria
      return qc.invalidateQueries({ queryKey: CLAVE_ESTADO });
    },
  });
  if (!estado.data?.usuario) return null;
  return (
    <div className="sesion-pie">
      <span title={estado.data.usuario}>{estado.data.usuario}</span>
      <button className="btn-link" onClick={() => salir.mutate()} disabled={salir.isPending}>
        Cerrar sesión
      </button>
    </div>
  );
}
