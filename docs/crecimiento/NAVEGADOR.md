# Navegador de las cuentas de TikTok (Chrome dedicado + Playwright por CDP)

Decidido por el operador el 2026-12-12, basado en el flujo de otro de sus proyectos. Reemplaza, **para TikTok**, el uso de Claude in Chrome: la extensión se desconectó a mitad de un cambio de cuenta y dejó TikTok sin sesión.

## Arquitectura
Playwright **no** abre su propio navegador. Se abre un **Chrome real** con un perfil dedicado y un puerto de depuración (CDP), y el MCP de Playwright **se conecta** a ese Chrome. El login lo hace el operador, y la sesión queda guardada en el perfil.

Por decisión del operador (2026-12-12) es **un solo Chrome para las dos cuentas de TikTok**:

| Navegador | Perfil (`--user-data-dir`) | Puerto CDP | MCP en Claude Code |
|---|---|---|---|
| Chrome TikTok de Clipeo (Fritz @nandoclips93 y Yolu @nandoclips08) | `%USERPROFILE%\ChromeProfiles\clipeo-tiktok` | 9231 | `playwright-tiktok` |

Los puertos 9222–9224 los usan otros proyectos del operador: no reutilizarlos.

YouTube y Facebook siguen en el Chrome **CLIPEO** con Claude in Chrome.

### Cambiar de cuenta (Fritz ↔ Yolu)
En ese Chrome se cambia con lo que autorizó el operador: **cerrar sesión → Iniciar sesión → Continuar con Google → elegir la cuenta**. Nunca se escribe contraseña. Si Google pide contraseña, código o un permiso nuevo, se para y se avisa.
- **Cuenta por defecto: Yolu (@nandoclips08)**, porque la revisión diaria de DMs de las 9:00 la lee. Después de trabajar en Fritz, **volver a dejar abierta la de Yolu**.
- La revisión diaria **no cambia de cuenta**: si encuentra otra cuenta abierta, avisa y termina.

## Puesta en marcha (una vez)
1. Abrir el Chrome con el acceso directo del escritorio **"Chrome TikTok Clipeo"** (creado el 2026-12-12: `chrome.exe --user-data-dir="%USERPROFILE%\ChromeProfiles\clipeo-tiktok" --remote-debugging-port=9231`), o con el script:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\chrome-clipeo.ps1
   ```
2. El **operador** inicia sesión en TikTok con "Continuar con Google" y la cuenta de **Yolu**. Para que después Claude pueda cambiar a Fritz sin contraseña, conviene que en ese Chrome queden guardadas **las dos** cuentas de Google: entrar una vez con cada una.
3. Registrar el MCP, una vez por máquina, dentro de la carpeta del proyecto:
   ```powershell
   claude mcp add -s local playwright-tiktok -- npx @playwright/mcp@0.0.86 --cdp-endpoint http://localhost:9231
   ```
   Las herramientas `mcp__playwright-tiktok__*` aparecen en las **sesiones nuevas** de Claude Code. El MCP solo conecta si ese Chrome está abierto.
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
