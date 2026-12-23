import { useQuery } from "@tanstack/react-query";
import { useLocation } from "react-router-dom";
import { api } from "./api/client";
import type { ClientePanel } from "./api/types";

/** Secciones que existen tanto en la vista "Todos" como dentro de un cliente (/c/<nicho>/…). */
const SECCIONES = ["nueva", "fuentes", "directos", "sesiones", "errores", "publicaciones", "negocio"];

/** CLIP-147: el cliente elegido va en la dirección (/c/<nicho>/…), así cada pestaña puede tener el suyo. */
export function useCliente() {
  const { pathname } = useLocation();
  const partes = pathname.split("/").filter(Boolean);
  const nicho = partes[0] === "c" && partes[1] ? decodeURIComponent(partes[1]) : null;
  const actual = (nicho ? partes[2] : partes[0]) ?? "";
  return {
    nicho,
    /** Sección abierta, para conservarla al cambiar de cliente. */
    seccion: SECCIONES.includes(actual) ? actual : "sesiones",
    /** Enlace interno que conserva el cliente elegido. */
    ruta: (camino: string) => (nicho ? `/c/${encodeURIComponent(nicho)}${camino}` : camino),
  };
}

export function useClientes(): ClientePanel[] {
  return useQuery({ queryKey: ["clientes"], queryFn: api.getClientes, staleTime: 60000 }).data ?? [];
}
