# Navegador de Clipeo (Chrome dedicado + Playwright por CDP)

Decidido por el operador el 2026-12-12, basado en el flujo de otro de sus proyectos. **Todo lo que no se puede hacer por consola o API y requiere manejar el navegador se hace aquí** (TikTok, YouTube, Facebook). Reemplaza a Claude in Chrome: la extensión se desconectó a mitad de un cambio de cuenta y dejó TikTok sin sesión. Colab, por ahora, lo levanta el operador.

## Arquitectura
Playwright **no** abre su propio navegador. Se abre un **Chrome real** con un perfil dedicado y un puerto de depuración (CDP), y el MCP de Playwright **se conecta** a ese Chrome. El login lo hace el operador, y la sesión queda guardada en el perfil.

Por decisión del operador (2026-12-12) es **un solo Chrome para todas las cuentas**:

| Navegador | Perfil (`--user-data-dir`) | Puerto CDP | MCP en Claude Code |
|---|---|---|---|
| **Chrome - Clipeo** (acceso directo del escritorio) | `%USERPROFILE%\ChromeProfiles\clipeo-tiktok` (el nombre de la carpeta quedó del primer día; no cambiarlo, se perderían las sesiones) | 9231 | `playwright-clipeo` |

Los puertos 9222–9224 los usan otros proyectos del operador: no reutilizarlos.

### Cuentas (ya logueadas; Claude nunca hace login)
- **TikTok y YouTube Shorts:** entran con la **cuenta de Google** de cada cliente.
- **Facebook Reels:** la **cuenta del operador**, con **switch a la Página** de cada uno de los 3 clientes.

### Cambiar de cuenta
**Los inicios de sesión y cambios de cuenta de TikTok (y YouTube) se hacen siempre con las cuentas de Google ya guardadas en este Chrome: Claude solo elige la cuenta.** No se escribe ninguna contraseña ni código: las sesiones de Google de cada cliente ya están guardadas en el perfil. Por eso la pantalla "Inicia sesión en TikTok" es **parte normal del cambio de cuenta** y no un motivo para detenerse (aclarado por el operador el 2026-12-15).

Pasos en TikTok web (no tiene "cambiar de cuenta"):
1. Cerrar sesión: menú del perfil → **Cerrar sesión** (o abrir `https://www.tiktok.com/logout`).
2. En "Inicia sesión en TikTok" → **Continuar con Google** (suele mostrar la etiqueta "Último inicio de sesión").
3. En el selector de Google (se abre en una ventana emergente) → **hacer clic en la cuenta del cliente** que corresponda.
4. Comprobar en el perfil que quedó la cuenta correcta (Yolu = @nandoclips08; Fritz = @nandoclips93).

Solo se para y se avisa si Google pide **contraseña, código, verificación o un permiso nuevo**, o si aparece un captcha.

**Si un clic no responde** (Playwright espera "visible, enabled and stable" y se agota): TikTok tiene superposiciones y animaciones que bloquean el clic normal. Usar `browser_run_code_unsafe` con `click({force: true})`, esperando la ventana emergente de Google con `page.context().waitForEvent('page')`; en los DM, el botón de enviar es `[aria-label="Enviar"]` dentro del iframe. Si tampoco responde después de 2 intentos, avisar al operador sin dejar la sesión a medias sin decirlo.

**Adjuntar imágenes en los DM desde TikTok web no funciona de forma fiable** (2026-12-14: la imagen quedó con error o no se abrió el selector). Las imágenes las envía el operador desde el celular.
- **Cuenta de TikTok por defecto: Yolu (@nandoclips08)**, porque la revisión diaria de DMs de las 9:00 la lee. Después de trabajar en Fritz, **volver a dejar abierta la de Yolu**.
- La revisión diaria **lee los DM de Yolu y de Fritz** (pedido del operador, 2026-12-29): cambia a Fritz y **vuelve siempre a dejar abierta la de Yolu**. Ante captcha, clave o código, para y avisa.

## Puesta en marcha (una vez)
1. Abrir el Chrome con el acceso directo del escritorio **"Chrome - Clipeo"** (creado el 2026-12-12: `chrome.exe --user-data-dir="%USERPROFILE%\ChromeProfiles\clipeo-tiktok" --remote-debugging-port=9231`), o con el script:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\chrome-clipeo.ps1
   ```
2. El **operador** deja guardadas en ese Chrome las cuentas de Google de los clientes (TikTok y YouTube) y su Facebook. En TikTok termina con **Yolu** abierta.
3. Registrar el MCP, una vez por máquina, dentro de la carpeta del proyecto:
   ```powershell
   claude mcp add -s local playwright-clipeo -- npx @playwright/mcp@0.0.86 --cdp-endpoint http://localhost:9231
   ```
   Las herramientas `mcp__playwright-clipeo__*` aparecen en las **sesiones nuevas** de Claude Code. El MCP solo conecta si ese Chrome está abierto.
4. Comprobar: `curl -s http://localhost:9231/json/version` devuelve JSON.

## Reglas de uso
- **Al terminar, dejar abierta la cuenta de Yolu** (ver "Cambiar de cuenta").
- **No cerrar** la ventana, el navegador ni las pestañas que no abrió Claude. Reutilizar la pestaña que ya existe.
- **Leer antes que capturar:** usar `browser_snapshot` antes que capturas de pantalla.
- **Sin cambios de estado** fuera de lo que autoriza el rol [Crecimiento] en `CLAUDE.md`. Nunca leer ni reportar cookies, tokens ni `localStorage`.
- **Captcha, contraseña o código:** detenerse y avisar al operador. No se resuelven captchas. La pantalla de inicio de sesión de TikTok **no** es motivo para detenerse: se entra con "Continuar con Google" eligiendo la cuenta guardada (ver "Cambiar de cuenta").
- **Ritmo humano:** pocas páginas por sesión, sin recorrer el perfil en bucle. Es la principal defensa contra la detección.

## Riesgo aceptado
TikTok puede detectar un navegador manejado por CDP. El riesgo es menor que con un navegador lanzado por Playwright, pero no es cero. Si aparecen captchas seguidos o avisos de "actividad inusual", parar y volver a Claude in Chrome.

## Problemas comunes
| Síntoma | Solución |
|---|---|
| El MCP no conecta | Ese Chrome no está abierto con el puerto: ejecutar el script |
| `json/version` no responde | Cerrar todas las ventanas de ese perfil y reabrir con el script |
| El MCP se queda colgado sin error, aunque `json/version` responde (2026-12-18) | Playwright ve una página **sin dirección** que nunca contesta. No hace falta cerrar Chrome: conectarse con un script corto de `playwright-core` (`connectOverCDP` al 9231) que salte las páginas con `url()` vacía, ponga límite de tiempo a cada paso y trabaje en una pestaña propia |
| Se cambia el nombre en TikTok y no se guarda (2026-12-27) | Después de *Guardar* sale «¿Establecer este apodo?»: falta **Confirmar**. La sesión abierta sigue mostrando el nombre anterior un rato: comprobarlo en el perfil público, sin sesión |
| TikTok muestra «Hubo un problema» (2026-12-27) | Demasiadas recargas seguidas: esperar un par de minutos antes de seguir |
| Al entrar, TikTok ofrece crear una clave de acceso | «Quizás más tarde»: es seguridad de la cuenta, lo decide el operador |
| No aparecen las herramientas | Abrir una sesión nueva de Claude Code |
