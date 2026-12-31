import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";

const ESPERA_MAX_MS = 120_000;

/** CLIP-178: apaga la máquina de la nube, siempre con confirmación. En la PC no aparece. */
export function ApagarMaquina() {
  const qc = useQueryClient();
  const [confirmando, setConfirmando] = useState(false);
  const maquina = useQuery({ queryKey: ["maquina"], queryFn: api.getMaquina, staleTime: Infinity });
  const apagar = useMutation({
    mutationFn: async (aunqueTrabaje: boolean) => {
      await api.apagar(aunqueTrabaje);
      // Hace la copia de respaldo antes de apagarse: se espera a que deje de responder
      const limite = Date.now() + ESPERA_MAX_MS;
      while (await api.getAcceso().catch(() => null)) {
        if (Date.now() > limite) throw new Error("La máquina está tardando en apagarse. Vuelve a intentarlo.");
        await new Promise((r) => setTimeout(r, 3000));
      }
    },
    onSuccess: () => {
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "acceso" });
      return qc.resetQueries({ queryKey: ["acceso"] });   // sin respuesta, la entrada ofrece Encender
    },
    onError: () => void maquina.refetch(),   // pudo empezar a trabajar entre la pregunta y la respuesta
  });
  if (!maquina.data?.se_puede_apagar) return null;
  if (apagar.isPending) return <p className="apagar-maquina" role="status">Guardando una copia y apagando…</p>;
  if (!confirmando)
    return (
      <div className="apagar-maquina">
        <button className="btn-link" disabled={maquina.isFetching}
          onClick={() => void maquina.refetch().then(() => setConfirmando(true))}>
          Apagar la máquina
        </button>
      </div>
    );
  const { trabajando, programando } = maquina.data;
  const ocupada = trabajando || programando;
  return (
    <div className="apagar-maquina" role="group" aria-label="Apagar la máquina">
      <p>
        {trabajando
          ? "Hay un video en proceso y se cortaría. Si es un directo, se retoma de madrugada."
          : programando
            ? "Se están programando los clips que aprobaste. Espera un minuto; si apagas ya, se programan al volver a encenderla."
            : "No hay nada en proceso. ¿Apagar la máquina?"}
      </p>
      {apagar.error && <p className="entrada-error" role="alert">{apagar.error.message}</p>}
      <div className="apagar-botones">
        <button className="apagar-si" onClick={() => apagar.mutate(ocupada)}>
          {ocupada ? "Apagar igual" : "Apagar"}
        </button>
        <button onClick={() => { apagar.reset(); setConfirmando(false); }}>Cancelar</button>
      </div>
    </div>
  );
}
