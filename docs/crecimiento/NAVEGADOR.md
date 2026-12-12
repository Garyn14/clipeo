# Navegador de las cuentas de TikTok (Chrome dedicado + Playwright por CDP)

Decidido por el operador el 2026-12-12, basado en el flujo de otro de sus proyectos. Reemplaza, **para TikTok**, el uso de Claude in Chrome con un solo perfil, que obligaba a cerrar la sesión de una cuenta para abrir la otra: así se rompió la revisión diaria de DMs.

## Arquitectura
Playwright **no** abre su propio navegador. Se abre un **Chrome real** con un perfil dedicado y un puerto de depuración (CDP), y el MCP de Playwright **se conecta** a ese Chrome. El login lo hace el operador una sola vez, y la sesión queda guardada en el perfil.

| Cuenta | Perfil (`--user-data-dir`) | Puerto CDP | MCP en Claude Code |
|---|---|---|---|
| TikTok · Fritz (@nandoclips93) | `%USERPROFILE%\ChromeProfiles\clipeo-fritz` | 9231 | `playwright-fritz` |
| TikTok · Yolu (@nandoclips08) | `%USERPROFILE%\ChromeProfiles\clipeo-yolu` | 9232 | `playwright-yolu` |

Los puertos 9222–9224 los usan otros proyectos del operador: no reutilizarlos.

YouTube y Facebook siguen en el Chrome **CLIPEO** con Claude in Chrome, porque ahí se cambia de cuenta sin cerrar sesión.

## Puesta en marcha (una vez)
1. Abrir cada Chrome:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\chrome-clipeo.ps1 fritz
   powershell -ExecutionPolicy Bypass -File scripts\chrome-clipeo.ps1 yolu
   ```
2. En cada ventana, el **operador** inicia sesión en TikTok con "Continuar con Google" y la cuenta que corresponde. Claude nunca escribe usuario, contraseña ni códigos.
3. Registrar los MCP, una vez por máquina, dentro de la carpeta del proyecto:
   ```powershell
   claude mcp add -s local playwright-fritz -- npx @playwright/mcp@0.0.86 --cdp-endpoint http://localhost:9231
   claude mcp add -s local playwright-yolu  -- npx @playwright/mcp@0.0.86 --cdp-endpoint http://localhost:9232
   ```
   Las herramientas `mcp__playwright-*__*` aparecen en las **sesiones nuevas** de Claude Code. El MCP solo conecta si ese Chrome está abierto.
4. Comprobar: `curl -s http://localhost:9231/json/version` devuelve JSON.

## Reglas de uso
- **Cada cuenta en su Chrome:** nunca cerrar la sesión de TikTok ni entrar a otra cuenta en esos perfiles.
- **No cerrar** la ventana, el navegador ni las pestañas que no abrió Claude. Reutilizar la pestaña que ya existe.
- **Leer antes que capturar:** usar `browser_snapshot` antes que capturas de pantalla.
- **Sin cambios de estado** fuera de lo que autoriza el rol [Crecimiento] en `CLAUDE.md`. Nunca leer ni reportar cookies, tokens ni `localStorage`.
- **Captcha o pantalla de login:** detenerse y avisar al operador. No se resuelven captchas.
- **Ritmo humano:** pocas páginas por sesión, sin recorrer el perfil en bucle. Es la principal defensa contra la detección.

## Riesgo aceptado
TikTok puede detectar un navegador manejado por CDP. El riesgo es menor que con un navegador lanzado por Playwright, pero no es cero. Si aparecen captchas seguidos o avisos de "actividad inusual", parar y volver a Claude in Chrome con un perfil por cuenta.

## Problemas comunes
| Síntoma | Solución |
|---|---|
| El MCP no conecta | Ese Chrome no está abierto con el puerto: ejecutar el script |
| `json/version` no responde | Cerrar todas las ventanas de ese perfil y reabrir con el script |
| No aparecen las herramientas | Abrir una sesión nueva de Claude Code |
