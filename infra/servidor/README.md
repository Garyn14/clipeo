# Clipeo en un servidor Linux (CLIP-173)

Deja el panel como un servicio que arranca solo y se levanta si se cae. Sirve en Ubuntu 24.04, x64 o arm64 (la `t4g.small`
de [`docs/NUBE.md`](../../docs/NUBE.md)). La máquina de AWS se crea, enciende, apaga y borra con [`infra/aws/maquina.py`](../aws/maquina.py).

## Instalar o actualizar

```bash
git clone https://github.com/Garyn14/clipeo.git && cd clipeo
sudo bash infra/servidor/instalar.sh
.venv/bin/python -m herramientas.acceso      # elegir usuario y contraseña
```

Para actualizar: `git pull` y otra vez el instalador. No toca los datos ni `/etc/clipeo.env`.

- **Cerrado de fábrica:** exige contraseña y solo escucha dentro de la máquina.
- **Motores apagados** (publicar, grabar, medir, ordenar la cola) en `/etc/clipeo.env`. Se encienden solo cuando la PC deje de
  hacer lo mismo: con los dos encendidos se publicaría dos veces.
- **Hora de Lima**, aunque el servidor esté en otra zona.

| Para | Comando |
|---|---|
| Ver si está vivo | `systemctl status clipeo` |
| Ver los mensajes | `journalctl -u clipeo -f` |
| Reiniciar (no corta un video a medias) | `sudo systemctl restart clipeo` |
| Cortar un clip de prueba | `.venv/bin/python infra/servidor/comprobar.py` |

## La pantalla

`npx vite build --mode nube` en `legacy/frontend` deja en `dist/` la pantalla lista para S3 + CloudFront: todo lo que empiece con
`/api/` va al servidor y el resto es la pantalla (una ruta que no sea un archivo devuelve `index.html`). Al conectar cuentas,
`YOUTUBE_REDIRECT_URI` y `FACEBOOK_REDIRECT_URI` llevan `/api` y hay que registrarlas en Google y Meta.

## Qué no viaja con git

Hay que copiarlo de la PC (etapa 5), con la PC detenida: el `.env`, `data/` (la cola, con los permisos de las cuentas),
`stream_data/` de lo que esté en curso y, en `legacy/edicion_video/assets/`, `caras/` y `modelos/face_recognition_sface_2021dec.onnx`.
También `cookies.txt` y lo que la PC haya aprendido y no esté subido: `legacy/contexto/` y `legacy/investigacion/`.
Las rutas `D:\...` guardadas en la cola se entienden solas. **`data/acceso.json` no se copia:** en el servidor se elige otra contraseña.

## Falta (etapa 2)

Nada de la etapa 2. La copia de respaldo es [`respaldo.py`](respaldo.py); el instalador la activa solo en AWS. El botón de encender lo maneja [`infra/aws/encender.py`](../aws/encender.py). La página en internet la maneja [`infra/aws/pagina.py`](../aws/pagina.py). En AWS, `secretos.py` trae las llaves de Claude y
Groq a la memoria cada vez que arranca el servicio.

## Cómo se comprueba

En cada PR, `.github/workflows/servidor.yml` corre este instalador en un Ubuntu arm64 real, tumba el panel para ver que revive,
entra, recorre sus pantallas, corta un clip y corre todas las pruebas.
