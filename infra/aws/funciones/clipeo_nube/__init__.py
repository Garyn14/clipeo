"""
clipeo_nube — Publicación delegada en AWS (CLIP-109, spike CLIP-87 opción E).

La PC decide qué sale y a qué hora; aquí solo se ejecuta "publica este clip en esta cuenta a esta hora".
  api.py        Lambda clipeo-api: la invoca la PC (encargar, cancelar, consultar, subir, cuenta).
  publicador.py Lambda clipeo-publicador: la dispara el Scheduler a la hora; publica con el mismo
                publicador de la PC (app/publicacion/facebook.py).
  almacen.py    DynamoDB (encargos), S3 (videos), SSM (tokens) y Scheduler.
"""
