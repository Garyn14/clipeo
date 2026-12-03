# Mapa de cuentas y levantamiento de Colab

> Decisión del operador (2026-11-19). Este repositorio es **público**: aquí no van correos, contraseñas ni tokens.
> Los datos concretos de cada cuenta están en **`cuentas.local.yaml`** (raíz, ignorado por git; plantilla
> `cuentas.example.yaml`). Ahí van solo cuentas e identificadores: los secretos siguen en `.env`.

## Reglas

1. **Claude nunca inicia sesión.** No escribe contraseñas, códigos ni tokens en ningún formulario. Si una sesión
   venció, se lo pide al operador, que inicia sesión en el panel del navegador.
2. **Claude sí puede usar las sesiones ya iniciadas.** Desde 2026-11-24 el **navegador de trabajo es el perfil de
   Chrome "CLIPEO"** con la extensión Claude in Chrome (carpeta en `cuentas.local.yaml` → `navegador.chrome_perfil`;
   Claude lo abre con `start chrome --profile-directory="<carpeta>"`). Ahí las sesiones persisten y las ventanas
   emergentes de autorización (TikTok, Google) funcionan; en el navegador integrado se bloquean. El integrado queda
   de respaldo (requiere ⋯ → **Conservar cookies → Compartidas**). En ese perfil solo van cuentas de Clipeo.
3. **TikTok:** nunca publicar, editar, borrar ni cambiar la visibilidad de los videos privados propios del operador.
   Solo se actúa sobre borradores de Clipeo que correspondan a clips aprobados.
4. Nunca cerrar sesión ni cambiar ajustes o credenciales de una cuenta.

## Cuentas

| Servicio | Cuenta | Dónde está el dato | Quién la usa |
|---|---|---|---|
| Google / **Colab** (transcripción) | Cuenta por defecto del operador | `cuentas.local.yaml` → `colab.defecto` | Claude levanta Colab solo, en el navegador integrado |
| Colab, cuenta de respaldo | Otra cuenta del operador, si se acaba el cupo de GPU | `cuentas.local.yaml` → `colab.respaldo` (la cambia el operador) | Operador |
| GitHub | `Garyn14` | `gh` CLI ya autenticado | Claude (PRs, comentarios) |
| Jira | `personal-clipeo.atlassian.net`, proyecto `CLIP` | Conector de Atlassian | Claude |
| TikTok (publicación) | Cuenta del nicho, conectada por OAuth en el panel → Publicaciones | `data/publicacion.db` (local) | Motor de publicación (borradores) |
| YouTube Shorts | Canal del nicho, conectado por OAuth en el panel | `data/publicacion.db` (local) | Motor de publicación (espejo) |

### Cuentas por cliente

Cada cliente tiene **un correo de Google** que es la llave de su TikTok y de su canal de YouTube Shorts (los correos
están en `cuentas.local.yaml` → `clientes.<nicho>.google`). Todas las sesiones, en el perfil de Chrome "CLIPEO".

| Cliente | Nicho | TikTok | YouTube Shorts |
|---|---|---|---|
| Tío Fritz | `zapatillas_peru` | @nandoclips93 (NandoClips 👟) | NandoClips👟 |
| Franco Vidal | `franco_vidal` | @nandoclips76 (nandoClips 📹) | NandoClips Vidal (@nandoclips76) |
| Tío Yolu | `tio_yolu` | @nandoclips08 (nandoClips 🔴) | nandoClips 🔴 (@nandoClips-q5q) |

**Al conectar o reconectar TikTok de un cliente, verificar la cuenta antes de aceptar** (nombre e identificador): el
2026-11-21 la conexión de Franco quedó por error con la cuenta de Fritz porque la autorización se abrió con otra sesión.
La app de TikTok de Clipeo (Clips Publicador) está en **sandbox**: cada cuenta nueva va primero a *Target users*.

Los Secrets del notebook (`HF_TOKEN`, `COLAB_AUTH_TOKEN`/`AUTH_TOKEN`) los carga el operador en Colab: Claude no
los ve ni los escribe.

## Levantar Colab (lo hace Claude, sin el operador)

**Regla del operador (2026-11-19):** buscar siempre el notebook **`CLIPEO_COLAB.ipynb`** (mismo nombre en ambas
cuentas). Si en una cuenta no se puede (sin GPU, cupo agotado, sin el notebook),
**cambiar a la otra cuenta**: las dos tienen la sesión de Google ya iniciada en el navegador integrado, así que el
cambio es solo de `?authuser=N` en la URL, sin iniciar sesión.

| Cuenta | `authuser` | Notebook |
|---|---|---|
| Principal (`colab.defecto` en `cuentas.local.yaml`) | 0 | `CLIPEO_COLAB.ipynb` |
| Respaldo (`colab.respaldo`) | 1 | `CLIPEO_COLAB.ipynb` |

1. Abrir `https://colab.research.google.com/?authuser=N` y buscar `CLIPEO_COLAB.ipynb` en *Abrir cuaderno* (o Drive). Comprobar
   que la cuenta activa (avatar) sea la esperada. Si no hay sesión iniciada en esa cuenta: **parar y avisar** al
   operador (Claude nunca inicia sesión).
2. Entorno de ejecución → GPU T4 (si queda en "Asignando…" varios minutos o conecta sin GPU, el cupo diario de esa
   cuenta probablemente se agotó: cambiar a la otra cuenta con `?authuser=N`, sin preguntar).
3. Ejecutar la **única celda** del notebook (CLIP-65) y **esperar en segundo plano ~3 min** (`sleep 180` en
   background); luego **una sola** revisión de la salida. La barra muestra la etapa; al final está la línea
   `URL_TUNEL=…`. Si una etapa falla, la salida dice cuál y muestra el log.
4. Copiar esa URL a `COLAB_TRANSCRIBE_URL` en el `.env` y comprobar con `colab_vivo` (o la página Fuentes).
5. **Al terminar de procesar, finalizar la sesión** de Colab: una sesión olvidada se come el cupo diario de GPU
   (2026-11-19: una sesión de 6 h dejó la cuenta principal sin GPU).
6. Si Colab pide dar acceso a un Secret, avisar al operador (es su decisión).

**Ahorro de tokens:** no vigilar Colab con esperas o capturas repetidas: temporizador en segundo plano y una sola
revisión. Con CLIP-65 son ~5 llamadas por levantamiento (antes ~30).

Ver también `docs/OPERACION.md` §2.

**Trucos para operar Colab desde el navegador integrado** (probados el 19–20-11):
- Escribir el contenido de una celda: `window.monaco.editor.getModels()[i].setValue("…")` (ver qué modelo es cada
  celda con `getModels().map(m => m.getValue().slice(0, 30))`).
- Diagnóstico sin tocar el notebook: **celda temporal** (Ctrl+Alt+N). La salida es angosta: agregar `| fold -w 36`.
- Paleta de comandos: botón "Comandos" (buscarlo con *find*) o Ctrl+Shift+P; el atajo Ctrl+M . no siempre responde.
- La URL del túnel también queda en `/content/tunel.log`; el servidor escribe en `/content/servidor.log`.
- Si la sesión se recicla a mitad de una tanda (error 530 o sin respuesta), los pasos quedan en error: reintentar desde
  *Errores*, una sesión por tanda.

## Otra máquina

Copiar `cuentas.local.yaml` a mano (igual que `.env`), o crearlo desde `cuentas.example.yaml`.
