import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { PageHeader } from "../components/ui";

// CLIP-152: alta de un cliente. Solo crea sus archivos; canales, directos y cuentas se agregan después.

export function NuevoCliente() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [nombre, setNombre] = useState("");
  const [descripcion, setDescripcion] = useState("");
  const [vende, setVende] = useState(false);
  const [venta, setVenta] = useState("");
  const [palabras, setPalabras] = useState("");
  const [reglas, setReglas] = useState("");
  const [tiktok, setTiktok] = useState("");

  const crear = useMutation({
    mutationFn: () =>
      api.crearCliente({ nombre, descripcion, venta: vende ? venta : "", palabras_clave: palabras.split(","), reglas, tiktok }),
    onSuccess: async (cliente) => {
      await queryClient.invalidateQueries({ queryKey: ["clientes"] });
      navigate(`/c/${encodeURIComponent(cliente.nicho)}/ajustes`);
    },
  });
  const completo = nombre.trim() && descripcion.trim() && (!vende || venta.trim());

  return (
    <section className="panel form-config">
      <PageHeader
        titulo="Nuevo cliente"
        descripcion="Crea su perfil básico. Después agregas sus canales y sus cuentas; nada se publica ni se graba solo."
      />
      <form
        onSubmit={(e) => {
          e.preventDefault();
          crear.mutate();
        }}
      >
        <label>
          Nombre
          <input type="text" value={nombre} maxLength={60} onChange={(e) => setNombre(e.target.value)} placeholder="Tío Yolu" required />
          <span className="hint">Como lo conoce la gente. Así saldrá en los títulos de los clips.</span>
        </label>
        <label>
          Quién es y qué hace
          <textarea
            rows={3}
            value={descripcion}
            onChange={(e) => setDescripcion(e.target.value)}
            placeholder="Vende zapatillas en Huánuco y transmite en vivo con su familia y sus trabajadores."
            required
          />
          <span className="hint">La IA lo usa para elegir los momentos. Incluye a las personas que salen con él o ella.</span>
        </label>
        <label>
          Objetivo
          <select value={vende ? "venta" : "viralidad"} onChange={(e) => setVende(e.target.value === "venta")}>
            <option value="viralidad">Que los clips tengan muchas vistas</option>
            <option value="venta">Vistas y también ventas</option>
          </select>
        </label>
        {vende && (
          <label>
            Qué vende
            <input type="text" value={venta} onChange={(e) => setVenta(e.target.value)} placeholder="Zapatillas a bajo precio" required />
          </label>
        )}
        <label>
          Otras formas de nombrarlo (opcional)
          <input type="text" value={palabras} onChange={(e) => setPalabras(e.target.value)} placeholder="yolu originals, matiwasi" />
          <span className="hint">Separadas por comas. Sirven para encontrarlo en videos de TV y prensa.</span>
        </label>
        <label>
          Cuidados (opcional)
          <textarea rows={2} value={reglas} onChange={(e) => setReglas(e.target.value)} placeholder="No mencionar a su expareja" />
          <span className="hint">Uno por línea. Ya incluye cuidados con menores, acusaciones y temas de salud.</span>
        </label>
        <label>
          Cuenta de TikTok donde se publicará (opcional)
          <input type="text" value={tiktok} onChange={(e) => setTiktok(e.target.value)} placeholder="@usuario" />
          <span className="hint">Solo sirve para medir sus vistas. Conectarla para publicar es un paso aparte.</span>
        </label>
        <button type="submit" className="btn btn-primary" disabled={!completo || crear.isPending}>
          {crear.isPending ? "Creando..." : "Crear cliente"}
        </button>{" "}
        <Link to="/">Cancelar</Link>
      </form>
      {crear.isError && <p className="error">{(crear.error as Error).message}</p>}
    </section>
  );
}
