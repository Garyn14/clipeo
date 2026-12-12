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
Se usa la opción **cambiar de cuenta** o, en TikTok web que no la tiene, **cerrar sesión → Iniciar sesión → Continuar con Google → elegir la cuenta**. Nunca se escribe contraseña. Si Google pide contraseña, código o un permiso nuevo, se para y se avisa.
- **Cuenta de TikTok por defecto: Yolu (@nandoclips08)**, porque la revisión diaria de DMs de las 9:00 la lee. Después de trabajar en Fritz, **volver a dejar abierta la de Yolu**.
- La revisión diaria **no cambia de cuenta**: si encuentra otra cuenta abierta, avisa y termina.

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
- **Captcha o pantalla de login:** detenerse y avisar al operador. No se resuelven captchas.
- **Ritmo humano:** pocas páginas por sesión, sin recorrer el perfil en bucle. Es la principal defensa contra la detección.

## Riesgo aceptado
TikTok puede detectar un navegador manejado por CDP. El riesgo es menor que con un navegador lanzado por Playwright, pero no es cero. Si aparecen captchas seguidos o avisos de "actividad inusual", parar y volver a Claude in Chrome.

## Problemas comunes
| Síntoma | Solución |
|---|---|
| El MCP no conecta | Ese Chrome no está abierto con el puerto: ejecutar el script |
| `json/version` no responde | Cerrar todas las ventanas de ese perfil y reabrir con el script |
| No aparecen las herramientas | Abrir una sesión nueva de Claude Code |
