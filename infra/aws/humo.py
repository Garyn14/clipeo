"""
humo.py — Prueba de humo REAL del stack clipeo-publicacion (CLIP-109), sin tocar Facebook.

Usa una cuenta ficticia (nicho prueba_humo, sin token): encargar sin video → subir → encargar → consultar →
cancelar, y un encargo para ya que el Scheduler dispara en ~1 min (termina en 'devolver' + 'reconectar').
Requiere la sesión del operador (aws login --profile clipeo-admin) y botocore[crt]. Después, borrar los
items humo-* de la tabla clipeo-encargos.

Uso:  python infra/aws/humo.py
"""
import json
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

import boto3
import requests

sys.stdout.reconfigure(encoding="utf-8")
s = boto3.Session(profile_name="clipeo", region_name="us-east-2")
lam = s.client("lambda")


def api(**ev):
    r = lam.invoke(FunctionName="clipeo-api", Payload=json.dumps(ev).encode())
    cuerpo = json.loads(r["Payload"].read())
    if r.get("FunctionError"):
        raise SystemExit(f"FALLA {ev['accion']}: {cuerpo}")
    return cuerpo


eid = f"humo-{uuid.uuid4().hex[:8]}"
print("consultar vacío:", api(accion="consultar", ids=[]))
enc = {"id": eid, "version": 1, "plataforma": "facebook", "nicho": "prueba_humo",
       "hora": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(), "slot": "x",
       "titulo": "humo", "texto": "humo", "metadatos": None, "duracion_s": 10.0}
print("encargar sin video:", api(accion="encargar", encargo=enc)["error"])
url = api(accion="subir", id=eid)["url"]
print("PUT video:", requests.put(url, data=b"\x00" * 1024, headers={"Content-Type": "video/mp4"}, timeout=30).status_code)
print("encargar:", api(accion="encargar", encargo=enc))
print("consultar:", api(accion="consultar", ids=[eid])["estados"][0]["estado"])
print("cancelar:", api(accion="cancelar", id=eid))

# Disparo real del Scheduler en ~1 min: sin token en el remoto → devolver + reconectar (no toca Facebook)
eid2 = f"humo-{uuid.uuid4().hex[:8]}"
enc2 = {**enc, "id": eid2, "hora": datetime.now(timezone.utc).isoformat()}
requests.put(api(accion="subir", id=eid2)["url"], data=b"\x00" * 1024, headers={"Content-Type": "video/mp4"}, timeout=30)
print("encargar para ya:", api(accion="encargar", encargo=enc2))
for _ in range(20):
    time.sleep(10)
    e = api(accion="consultar", ids=[eid2])["estados"][0]
    if e["estado"] == "terminado":
        break
print("disparo del Scheduler:", e["estado"], e.get("resultado"), e.get("cuenta"), "-", e.get("mensaje"))
