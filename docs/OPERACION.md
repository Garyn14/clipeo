# Guía de operación (CLIP-58)

Cómo se opera Clipeo día a día en la laptop del operador, y cómo montarlo en otra máquina. Comandos desde la raíz del
repo (`D:\clipeo` en la laptop) salvo que se indique `legacy/`.

## 1. Levantar todo

```bash
python -m herramientas.levantar
```

Arranca la API con el motor de publicación y el panel de revisión (http://localhost:5173), y muestra si las cuentas de
TikTok y YouTube están conectadas y si el túnel de Colab vive. **Ctrl+C** lo apaga. Mientras esté apagado, la cola de
publicación espera.

## 2. Colab (transcripción, obligatoria)

La transcripción se hace **solo en Colab** (WhisperX local no se usa).

> Claude puede levantarlo solo en el navegador integrado con la cuenta por defecto: ver `docs/CUENTAS.md`.

1. Abrir el notebook de la cuenta (una sola celda; ver `legacy/colab/README.md`) con los Secrets `HF_TOKEN` y
   `COLAB_AUTH_TOKEN` (o `AUTH_TOKEN`) con "Acceso del notebook".
2. GPU T4 → ejecutar la celda. Barra de progreso; listo en ~3 min, sin reiniciar la sesión.
3. Copiar la línea `URL_TUNEL=https://….trycloudflare.com` a `COLAB_TRANSCRIBE_URL` en `.env`.
4. Al terminar, **finalizar la sesión** (ahorra el cupo de GPU). Si se acaba el cupo, usar la cuenta de respaldo.

El pipeline comprueba el túnel antes de descargar y para con un mensaje si está caído (CLIP-56).

## 3. Producir clips

- **Kick (CLIP-70):** en *Fuentes → Administrar fuentes → Agregar fuente* elegir tipo **Kick**, rol **Propio** (es el
  único que admite) y pegar `kick.com/usuario`. "Buscar ahora" trae sus **directos grabados** (no el vivo). Kick guarda
  pocos: conviene buscar seguido. Un directo de 1 h son ~2 tramos de transcripción y ~1 GB de descarga en 1080p.
- **Fuentes fijas del cliente (recomendado):** panel → **Fuentes** → *Ejecutar* (lo nuevo de sus canales y de los
  noticieros desde la última revisión) → marcar candidatos → *Procesar*. Sin cron: se corre a mano cuando quieras.
  Por terminal, desde `legacy/`: `python -m investigacion.fuentes_estaticas ejecutar zapatillas_peru` y luego
  `procesar zapatillas_peru --todos`. Los canales se editan en `legacy/investigacion/zapatillas_peru/fuentes.yaml`.
- **Medios (TV/prensa):** desde `legacy/`
  ```bash
  python -m investigacion.fuentes_medios buscar zapatillas_peru --sobre fritz
  python -m investigacion.fuentes_medios listar zapatillas_peru
  python -m investigacion.fuentes_medios procesar zapatillas_peru 1 3
  ```
- **Un video suelto:** `python legacy/pipeline.py --video "<url>" --config zapatillas_peru --colab`
  (medios: agregar `--medios --sobre fritz`).

## 4. Revisar y publicar

1. Panel → sesión → círculo **Revisión** → Aprobar / Editar / Descartar → **Finalizar revisión**.
   Los avisos **⚠** son del control de calidad (CLIP-51/52): mirar el clip antes de aprobar.
2. Al aprobar, el clip entra a la cola: **YouTube** se publica solo (público) en los horarios 8/12/16/20;
   **TikTok** llega como borrador a la app (Actividad) y el operador lo publica desde el celular con el texto del panel.
3. "Enviar ahora" en Publicaciones lo manda sin esperar el horario.
4. Publicado en TikTok → pegar el link en "Link del video ya publicado" de la revisión.

**Regla:** la cuenta de TikTok tiene videos privados del operador. **Nunca** publicarlos ni tocarlos.

## 5. Medir y aprender (semanal)

Desde `legacy/`:

```bash
python -m investigacion.medir_publicados zapatillas_peru
python -m investigacion.restringidos zapatillas_peru revision.csv --cuenta Fritz   # si hay revisión nueva de TikTok Studio: los frenados en «Para ti» no cuentan (CLIP-169)
python -m investigacion.aprendizaje zapatillas_peru
python -m evaluacion.experimento_titulo zapatillas_peru
```

## 6. Montar en otra máquina

1. Python 3.10+, Node.js, FFmpeg, `yt-dlp`; `pip install -r legacy/requirements.txt`; `npm install` en
   `legacy/frontend`.
2. Copiar el `.env` (secretos: **nunca** por chat ni al repo) y la carpeta `data/` (base de publicación con las cuentas). Copiar también `cuentas.local.yaml`
   (mapa de cuentas, ignorado por git; ver `docs/CUENTAS.md`).
   Si no se copia `data/`, hay que reconectar TikTok y YouTube en el panel.
3. `.env` con rutas relativas a la raíz: `CLIPEO_STREAM_DATA=stream_data`, `PUBLICACION_DB=data/publicacion.db`.
4. Modelo SFace (37 MB, fuera del repo): ver `legacy/edicion_video/assets/modelos/README.md`.
5. Caras de referencia de Fritz (dato biométrico, fuera del repo):
   `python -m edicion_video.referencia_cara fritz <videos de su canal>` desde `legacy/`.
6. `python -m herramientas.levantar`.

## Usuario y contraseña del panel (CLIP-172)

- **En la PC es opcional.** Sin contraseña, el panel funciona como siempre y solo atiende a la propia computadora.
- **Elegirla o cambiarla:** en una terminal, desde la raíz del repo, `python -m herramientas.acceso`. No se ve al escribirla y vale
  al instante, sin reiniciar. Cambiarla cierra todas las sesiones abiertas.
- **Si se olvida:** se vuelve a correr el mismo comando en la máquina. No hay recuperación desde la web, a propósito.
- **Sesión:** dura 30 días o hasta *Cerrar sesión* (abajo a la izquierda). Con 5 fallos en un minuto hay que esperar.
- **Dónde queda:** `data/acceso.json` (fuera de git; `CLIPEO_ACCESO` cambia la ruta). Solo guarda huellas, nunca la contraseña.
- **En un servidor:** `PANEL_EXIGIR_ACCESO=1` (sin contraseña elegida no entra nadie), `FRONTEND_URL` con la dirección https del panel
  y `VITE_API_BASE_URL` al compilar la pantalla. El panel y el servidor deben compartir el mismo sitio para que la sesión viaje.
- **Programas que consultan `localhost:8000`** (p. ej. `infra/aws/conciliar.py`) reciben 401 si la PC tiene contraseña.
