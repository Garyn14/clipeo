# CLIP-106 · Spike: entrada por cliente y configuración general aparte

**Fecha:** 2026-12-22 · **Rol:** [Líder técnico] · **Estado:** propuesta, pendiente de decisión del operador.

## Problema
El panel mezcla a todos los clientes. Publicaciones, Fuentes y Negocio ya se abren por cliente, pero Sesiones, Errores y
Directos muestran todo junto, y Configuración es una sola página global. La entrada (`/`) es "Nueva corrida".

## Qué es general y qué es de cada cliente

| Ajuste | Dónde vive hoy | Debe ser |
|---|---|---|
| Motor de transcripción, Colab, Groq, Hugging Face | `.env` (Configuración) | General |
| IA y perfiles de Claude | `.env` y perfiles locales | General |
| Credenciales de las apps de TikTok, YouTube y Facebook | `.env` | General |
| AWS, simulación y pruebas | `.env` | General |
| Lista de exclusión (R-01) | `config/exclusion.yaml` | General |
| Cuentas conectadas, horarios, tope diario, PC o AWS | base de publicación, por nicho | **Cliente** (ya lo es) |
| Canales, palabras y cuentas de directos | `investigacion/<nicho>/*.yaml` | **Cliente** (ya lo es) |
| Memoria editorial | `contexto/nichos/<nicho>.yaml` | **Cliente** (ya lo es) |
| Marca (Vacilón, Chamba) | `config/marcas.yaml`, por nicho | **Cliente** (hoy no se ve en el panel) |
| 6 herramientas de edición (`EDICION_*`) | `.env`, un interruptor para todos | **Mixto:** valor general y excepción por cliente |

## Qué pantallas cambian

| Pantalla | Hoy | Falta |
|---|---|---|
| Publicaciones, Fuentes, Negocio | Ya reciben el nicho | Tomarlo del cliente elegido |
| Sesiones, Errores | Todo junto, con filtros que no son por cliente | Filtrar; el dato `config` ya viene |
| Directos | Todos los clientes en una página | Mostrar solo los del cliente |
| Nueva corrida | Se elige el canal a mano | Preseleccionar el cliente |

**Datos incompletos:** 42 de 155 sesiones llegan sin cliente. 28 son capturas de directo, cuyo cliente se puede obtener de la
captura; 14 son antiguas y quedarían en "Sin cliente", visibles desde "Todos".

**Hallazgo:** el selector de "Nueva corrida" ofrece como canales `exclusion`, `marcas` y `pantalla_partida`, que son archivos de
configuración. Se corrige en el ticket 1.

## Alternativas

| Opción | A favor | En contra |
|---|---|---|
| A. Selector de cliente fijo arriba | El cambio más chico | Se olvida cuál está elegido; la configuración sigue mezclada |
| **B. Portada con un cuadro por cliente y rutas `/c/<nicho>/…`** (recomendada) | La dirección dice en qué cliente estás; permite dos clientes en dos pestañas; coincide con la idea del operador | Hay que mover rutas y enlaces |
| C. Un panel separado por cliente | Aislamiento total | Triplica procesos y mantenimiento; Colab, Groq y Claude son compartidos |

## Diseño propuesto (B)
- `/` es la portada: un cuadro por cliente con sus pendientes, más "Todos" y "Configuración general".
- `/c/<nicho>/…` contiene las pantallas actuales ya filtradas. El menú lateral muestra el cliente y permite cambiarlo.
- El cliente va en la **ruta**, no en una cookie. El almacenamiento local solo recuerda el último usado.
- Las rutas actuales siguen funcionando como la vista "Todos", para no romper enlaces ni los de los correos.
- `config/clientes.yaml` (versionado, ADR-015): nombre visible, orden y excepciones de edición. Sin excepción, manda lo general.
- **No es seguridad:** sin contraseña solo ordena el trabajo de un operador. Si entra otra persona, hace falta otra solución.

## Tickets propuestos

| # | Ticket | Tamaño | Riesgo |
|---|---|---|---|
| 1 | Portada, rutas por cliente y filtro en Sesiones, Errores y Directos | Mediano | Bajo: no toca el pipeline |
| 2 | Partir Configuración: general y "Ajustes del cliente" (cuentas, horarios, marca) | Mediano | Bajo |
| 3 | Herramientas de edición por cliente, con valor general de respaldo | Chico a mediano | Medio: toca el corte |
| 4 | "Nuevo cliente" desde la portada (con Q6, CLIP-26) | Grande | Después, cuando haya cliente nuevo |

**Recomendación:** hacer el 1 y el 2 juntos, luego el 3.

## Decisiones del operador
1. ¿Franco Vidal aparece en la portada aunque esté en pausa? Propuesta: sí, marcado "en pausa".
2. ¿`streamers_peru` (6 sesiones) es un cliente? Propuesta: no; se ve desde "Todos".
