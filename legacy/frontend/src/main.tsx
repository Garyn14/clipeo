import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
// CLIP-84: tipografía local (sin CDN) y sistema de diseño antes de los estilos de cada página.
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "./index.css";
import "./styles/tokens.css";
import "./styles/base.css";
import App from "./App.tsx";
import { Acceso } from "./components/Acceso";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <Acceso>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </Acceso>
    </QueryClientProvider>
  </StrictMode>,
);
