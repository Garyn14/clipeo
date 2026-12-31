#!/usr/bin/env bash
# CLIP-173: deja el panel de Clipeo como servicio en un Ubuntu 24.04 (x64 o arm64). Se puede repetir: actualiza sin borrar datos.
#
#   git clone https://github.com/Garyn14/clipeo.git && cd clipeo && sudo bash infra/servidor/instalar.sh
#
# Corre con el usuario dueño de la carpeta, nunca con root. Solo escucha dentro de la propia máquina.
# Los motores (publicar, grabar, medir, ordenar la cola) nacen APAGADOS: con la PC todavía encendida se publicaría dos veces.
set -euo pipefail

[ "$(id -u)" = 0 ] || { echo "Córrelo con sudo."; exit 1; }
RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
USUARIO="$(stat -c %U "$RAIZ")"
[ "$USUARIO" != root ] || { echo "La carpeta $RAIZ es de root: clónala con un usuario normal."; exit 1; }
CASA="$(getent passwd "$USUARIO" | cut -d: -f6)"
VENV="$RAIZ/.venv"
AJUSTES=/etc/clipeo.env

echo "== Programas"
export DEBIAN_FRONTEND=noninteractive
for i in 1 2 3; do
  timeout 180 apt-get update -q && timeout 400 apt-get install -y -q --no-install-recommends ffmpeg python3-venv git && break
  [ "$i" = 3 ] && { echo "No se pudieron instalar los programas."; exit 1; }
  sleep 10
done

echo "== Dependencias de Python"
[ -x "$VENV/bin/python" ] || sudo -u "$USUARIO" python3 -m venv "$VENV"
sudo -u "$USUARIO" "$VENV/bin/pip" install -q --disable-pip-version-check -r "$RAIZ/requirements-servidor.txt"
sudo -u "$USUARIO" mkdir -p "$RAIZ/stream_data" "$RAIZ/data"

if [ ! -f "$AJUSTES" ]; then
  install -m 600 /dev/stdin "$AJUSTES" <<'AJ'
# Ajustes de esta máquina (no van a git). Tras cambiarlos: sudo systemctl restart clipeo
# Dirección https del panel, sin barra final:
# FRONTEND_URL=https://xxxx.cloudfront.net
# Escuchar a CloudFront por la red privada (solo si el cortafuegos de la máquina no deja pasar a nadie más):
# CLIPEO_HOST=0.0.0.0

# Motores: 0 = apagado. Encenderlos SOLO cuando la PC deje de hacer lo mismo.
PUBLICACION_MOTOR=0
DIRECTOS_MOTOR=0
MEDICION_MOTOR=0
REVISION_COLA_MOTOR=0
AJ
fi

# En la máquina de AWS los clips se cortan en Lambda (CLIP-175); en cualquier otro servidor, en él mismo
EN_AWS=""; CORTE=""; TRAER=""; CUBO=""; PROCESOS=2; APAGAR=""
if [ -n "$(curl -s -m 2 -X PUT -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' http://169.254.169.254/latest/api/token | head -c 5)" ] \
   && [ "$(cat /sys/class/dmi/id/sys_vendor 2>/dev/null)" = "Amazon EC2" ]; then
  EN_AWS=1; CORTE=lambda
  # Trabaja sola (CLIP-177): un video a la vez, que solo tiene 2 GB de memoria, y se apaga al terminar
  PROCESOS=1; APAGAR=/run/clipeo/apagar
  # Clientes cuyos directos trae esta máquina (CLIP-176). Los mismos de NICHOS en infra/aws/maquina.py
  TRAER=tio_yolu
  CUBO="clipeo-videos-$("$VENV/bin/python" -c 'import boto3; print(boto3.client("sts", region_name="us-east-2").get_caller_identity()["Account"])')"
fi

echo "== Servicio"
cat > /etc/systemd/system/clipeo.service <<UNIDAD
[Unit]
Description=Clipeo (panel y motores)
After=network-online.target
Wants=network-online.target

[Service]
User=$USUARIO
WorkingDirectory=$RAIZ/legacy/backend
Environment=PATH=$VENV/bin:$CASA/.local/bin:/usr/local/bin:/usr/bin:/bin
Environment=TZ=America/Lima
Environment=PYTHONUNBUFFERED=1
Environment=PANEL_EXIGIR_ACCESO=1
Environment=CLIPEO_HOST=127.0.0.1
Environment=CLIPEO_STREAM_DATA=$RAIZ/stream_data
Environment=PUBLICACION_DB=$RAIZ/data/publicacion.db
Environment=CORTE_MOTOR=$CORTE
Environment=DIRECTOS_TRAER=$TRAER
Environment=CLIPEO_CUBO_VIDEOS=$CUBO
Environment=DIRECTOS_MAX_PROCESOS=$PROCESOS
Environment=TURNO_APAGAR=$APAGAR
RuntimeDirectory=clipeo
EnvironmentFile=$AJUSTES
# Llaves de Claude y Groq: de AWS a la memoria, nunca al disco (secretos.py)
ExecStartPre=+$VENV/bin/python $RAIZ/infra/servidor/secretos.py
EnvironmentFile=-/run/clipeo-secretos.env
ExecStart=$VENV/bin/python -m uvicorn app.main:app --host \${CLIPEO_HOST} --port 8000
Restart=always
RestartSec=5
# Reiniciar el panel no corta un video a medias, y si falta memoria cae ese proceso y no todo el panel
KillMode=process
OOMPolicy=continue

[Install]
WantedBy=multi-user.target
UNIDAD
# Copia de respaldo (respaldo.py): cada hora mientras está encendida y una última al apagar. Solo en AWS.
if [ -n "$EN_AWS" ]; then
  COPIA="$VENV/bin/python $RAIZ/infra/servidor/respaldo.py hacer"
  cat > /etc/systemd/system/clipeo-respaldo.service <<UNIDAD
[Unit]
Description=Copia de respaldo de Clipeo
After=network-online.target
[Service]
Type=oneshot
User=$USUARIO
Environment=TZ=America/Lima
Nice=10
ExecStart=$COPIA
UNIDAD
  cat > /etc/systemd/system/clipeo-respaldo.timer <<UNIDAD
[Unit]
Description=Copia de respaldo cada hora
[Timer]
OnBootSec=10min
OnUnitActiveSec=1h
[Install]
WantedBy=timers.target
UNIDAD
  # Al apagar se detiene antes que la red (por el After) y su ExecStop hace la última copia
  cat > /etc/systemd/system/clipeo-respaldo-al-apagar.service <<UNIDAD
[Unit]
Description=Copia de respaldo al apagar
After=network-online.target systemd-resolved.service
Wants=network-online.target
[Service]
Type=oneshot
RemainAfterExit=yes
User=$USUARIO
Environment=TZ=America/Lima
ExecStart=/bin/true
ExecStop=$COPIA
TimeoutStopSec=90
[Install]
WantedBy=multi-user.target
UNIDAD
  # Apagarse sola: el panel, que no es root, solo puede dejar el archivo (app/directos/turno.py). /run se vacía al apagar.
  cat > /etc/systemd/system/clipeo-apagar.path <<UNIDAD
[Unit]
Description=Espera a que Clipeo termine su trabajo
[Path]
PathExists=$APAGAR
[Install]
WantedBy=multi-user.target
UNIDAD
  cat > /etc/systemd/system/clipeo-apagar.service <<UNIDAD
[Unit]
Description=Apagar la máquina de Clipeo
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/bin/systemctl poweroff
UNIDAD
  systemctl daemon-reload
  systemctl enable -q --now clipeo-respaldo.timer clipeo-respaldo-al-apagar.service clipeo-apagar.path
fi
systemctl daemon-reload
systemctl enable -q clipeo
systemctl restart clipeo

for _ in $(seq 1 45); do
  if curl -fs -m 2 http://127.0.0.1:8000/health >/dev/null; then
    echo "Listo: el panel corre como servicio con el usuario $USUARIO."
    [ -f "$RAIZ/data/acceso.json" ] || echo "Falta elegir la contraseña:  cd $RAIZ && .venv/bin/python -m herramientas.acceso"
    exit 0
  fi
  sleep 1
done
echo "El panel no respondió. Últimos mensajes:"; journalctl -u clipeo -n 40 --no-pager
exit 1
