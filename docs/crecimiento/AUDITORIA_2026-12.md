# Auditoría de cuentas · 2026-12-09 (Tío Fritz y Tío Yolu)

Revisión **de solo lectura** pedida por el operador (Franco Vidal queda fuera por baja reacción). Hecha en el perfil de
Chrome CLIPEO cambiando de cuenta de Google (sin iniciar sesión), YouTube Studio, TikTok Studio y las Páginas de
Facebook, más lecturas públicas. **No se cambió nada.**

## Resumen por cuenta

| Cuenta | Seguidores | Alcance reciente | Perfil | Estado / restricciones |
|---|---|---|---|---|
| **TikTok · Fritz** `@nandoclips93` | **2,1 mil** | **168,4 mil vistas en 7 días** (+1.482 %), 1,1 mil visitas al perfil | Bio genérica "Clipper de empresarios peruanos 🇵🇪🔥 \| Negocios: DM" (no nombra a Fritz); foto de marca | Región Perú, pública, comentarios abiertos. **Cuenta de empresa** (tiene "Centro para empresas" y "Verificación de la empresa"). **TikTok Studio no muestra Monetización.** |
| **TikTok · Tío Yolu** `@nandoclips08` | **53** | 1.459 "me gusta" en total | Bio **"Clips variados"**; **foto genérica** (avatar de stock); 3 videos fijados ✔ | Revisado por el perfil público: TikTok web no permite cambiar de cuenta sin cerrar sesión (no se cierra sesión). |
| **YouTube · Fritz** "NandoClips👟" | **21** (+16 en 28 d) | 30,9 mil vistas y 95,7 h en 28 días | Foto de marca ✔; **sin banner**; **sin descripción**; **sin palabras clave**; identificador automático **@NandoClips-n6l** | Shorts sin avisos ni restricciones. Comentario sin responder: "¿Dónde es la tienda?". |
| **YouTube · Tío Yolu** "nandoClips 🔴" | **1** | 789 vistas y 2,4 h en 28 días; último Short **0 vistas a las 10 h** | **Foto genérica**; descripción "Clips variados"; **sin palabras clave**; identificador automático @nandoClips-q5q | Shorts sin avisos. **País de residencia sin configurar**; audiencia "revisar en cada video" (no fijada como "No es para niños"); solo **funciones estándar** (intermedias/avanzadas sin activar: requieren verificar por teléfono). |
| **Facebook · Fritz** "NandoClips-zpt" | **0** | (ver hallazgo 1) | **Sin bio, sin contacto, sin links**; categoría "Sitio web de entretenimiento" | Herramientas de la Página (Panel, Estadísticas, Monetización) solo visibles al cambiar a la Página. |
| **Facebook · Tío Yolu** "NandoClips-yol" | **0** | **Reels con 0–1 vista** tras ~20 publicados | **Foto genérica**, sin bio ni información | Igual que la anterior. |

## Hallazgos priorizados

1. **Facebook no está distribuyendo nada (crítico).** Las dos Páginas tienen 0 seguidores y los Reels de NandoClips-yol
   tienen 0–1 vista. La causa más probable: la app de Meta **"Clipeo Publicador" está en modo desarrollo** (CLIP-101) y,
   en ese modo, lo que una app publica **solo lo ven las personas con un rol en la app**. Sin sesión, la Página muestra
   sus fotos pero **ningún Reel**. **Verificación** (operador): abrir la Página desde otra cuenta de Facebook (o pedirle
   a alguien) y ver si aparecen los Reels; o revisar en developers.facebook.com el modo de la app. **Si se confirma**,
   hay que pasar la app a **modo en vivo** (Meta pide URL de política de privacidad y puede pedir revisión de permisos
   como `pages_manage_posts`): es un ticket técnico + acción del operador. Mientras tanto, los Reels publicados **no
   suman alcance**.
2. **YouTube · Tío Yolu: canal sin configurar.** País vacío, sin palabras clave, foto genérica, descripción mínima, sin
   funciones intermedias. Con 1 suscriptor y Shorts de 0–31 vistas, el canal no tiene señales para que YouTube lo
   muestre en Perú. Arreglo de perfil (autorizado) + **país = Perú** + verificación por teléfono (operador).
3. **YouTube · Fritz funciona pese a un perfil vacío**: sin descripción, sin banner, sin palabras clave, identificador
   automático. Completarlo es barato y ayuda a búsqueda y a la conversión de visitas en suscriptores (hoy 21).
4. **TikTok · Fritz es la cuenta estrella** (168 mil vistas/semana), pero su bio no dice de quién son los clips ni lleva
   al creador o a la tienda; hay intención de compra en comentarios ("¿dónde es la tienda?", precios). Es una **cuenta
   de empresa**: limita la música comercial y, en general, **excluye del programa de recompensas** de TikTok.
5. **TikTok · Tío Yolu** con 53 seguidores, bio "Clips variados" y foto genérica: misma receta de perfil que Fritz.
6. **Comentarios sin responder** (YouTube "¿Dónde es la tienda?", TikTok con 154 comentarios en 7 días): responder es
   señal de cuenta activa y oportunidad de venta para el cliente.
7. **Monetización:** YouTube tiene un primer nivel (membresías, Supers, Shopping) con **500 suscriptores + 3 videos en 90
   días + 3 M de vistas de Shorts en 90 días**; el pleno pide 1.000 + 10 M. Fritz: 21 suscriptores y 7,3 mil vistas de
   Shorts válidas (al 4-12). TikTok no muestra monetización (cuenta de empresa o no disponible); Facebook, a revisar
   cambiando a la Página.

## Plan de acción propuesto (a aprobar)

| # | Acción | Quién | Autorización |
|---|---|---|---|
| 1 | Verificar si los Reels se ven desde otra cuenta; revisar el modo de la app de Meta | Operador (5 min) | — |
| 2 | Si se confirma: ticket técnico para pasar la app a modo en vivo (política de privacidad, revisión de permisos) | Líder técnico + operador | OK explícito (términos de Meta) |
| 3 | Completar perfiles de las 6 cuentas: nombre `NandoClips · <Creador>`, bio con crédito al creador y frecuencia, foto de marca, links cruzados, banner (YouTube), categoría (Facebook) | [Crecimiento] | Autorizado (se anota en la bitácora) |
| 4 | YouTube: país Perú, palabras clave, audiencia "No es para niños" a nivel canal, descripción | [Crecimiento] | Autorizado |
| 5 | YouTube Tío Yolu: verificación por teléfono (funciones intermedias) | Operador | Es de seguridad |
| 6 | Responder comentarios con intención de compra (texto que el operador aprueba la primera vez) | [Crecimiento] + operador | Mensajes: borrador |
| 7 | Decidir si TikTok · Fritz sigue como cuenta de empresa (link en bio y estadísticas) o pasa a creador (música y recompensas) | Operador | Configuración de cuenta |
