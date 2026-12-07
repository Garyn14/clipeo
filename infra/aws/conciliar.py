"""conciliar.py — Compara la cola local (Facebook · Tío Yolu) con los encargos en AWS (clipeo-encargos). Solo lectura.

Requiere el backend corriendo (localhost:8000) y la sesión del operador (perfil clipeo). Uso: python infra/aws/conciliar.py
"""
import sys
import boto3
import requests

sys.stdout.reconfigure(encoding="utf-8")
pubs = requests.get("http://localhost:8000/publicaciones", params={"plataforma": "facebook", "nicho": "tio_yolu"},
                    timeout=15).json()
ddb = boto3.Session(profile_name="clipeo", region_name="us-east-2").client("dynamodb")
items = {}
for page in ddb.get_paginator("scan").paginate(TableName="clipeo-encargos"):
    for it in page["Items"]:
        items[it["id"]["S"]] = {k: list(v.values())[0] for k, v in it.items()}
vistos = set()
for p in sorted((p for p in pubs if p.get("remoto_id")), key=lambda p: p.get("remoto_hora") or ""):
    a = items.get(p["remoto_id"], {})
    vistos.add(p["remoto_id"])
    print(f"pub {p['id']:>4} {p['clip_id']:<14} local={p['estado']:<10} pend={p['remoto_pendiente']} "
          f"hora={(p.get('remoto_hora') or '')[:16]} | aws={a.get('estado', '-'):<10} {a.get('resultado', '') or ''} "
          f"{a.get('publish_id', '') or ''}")
print("en AWS sin pub local:", [k for k in items if k not in vistos])
print("en_cola sin remoto:", sum(1 for p in pubs if p["estado"] == "en_cola" and not p.get("remoto_id")))
