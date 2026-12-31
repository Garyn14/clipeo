from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import puerta
from app.directos import turno, vigilante
from app.publicacion import motor
from app.routers import acceso, clips, config, directos, errores, estado, maquina, publicaciones, runs, sessions, fuentes, negocio
from app.services import medicion, review_actions, revision_cola


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Texto para TikTok de las publicaciones encoladas antes de que existiera (idempotente)
    review_actions.completar_textos_publicacion()
    # Motor de publicación: revisa al arrancar y cada 10 min (PUBLICACION_MOTOR=0 lo apaga)
    motor.iniciar()
    # CLIP-88: vigilante de directos (DIRECTOS_MOTOR=0 lo apaga)
    vigilante.iniciar()
    # CLIP-177: en la máquina de AWS, procesa de madrugada y se apaga sola (en la PC no hace nada)
    turno.iniciar()
    # CLIP-157: mide los clips publicados a los 2 y 7 días (MEDICION_MOTOR=0 lo apaga)
    medicion.iniciar()
    # CLIP-160: una vez al día adelanta los temas del momento en cada cola (REVISION_COLA_MOTOR=0 lo apaga)
    revision_cola.iniciar()
    yield
    revision_cola.detener()
    medicion.detener()
    turno.detener()
    vigilante.detener()
    motor.detener()


app = FastAPI(title="Idea Millonaria — Panel", version="0.1.0", lifespan=lifespan)

# CLIP-172: sin sesión no se ve ni se cambia nada. CORS va después (por fuera) para que el panel pueda leer el 401.
app.add_middleware(puerta.Puerta)
app.add_middleware(puerta.Prefijo)   # CLIP-173: por fuera de la puerta, que ve la ruta ya sin /api
app.add_middleware(
    CORSMiddleware,
    allow_origins=puerta.origenes(),
    allow_credentials=True,   # la sesión viaja en una cookie
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(acceso.router)    # CLIP-172: entrar y salir
app.include_router(config.router)
app.include_router(sessions.router)
app.include_router(runs.router)
app.include_router(clips.router)
app.include_router(errores.router)
app.include_router(publicaciones.router)
app.include_router(fuentes.router)   # S14: fuentes estáticas por nicho
app.include_router(negocio.router)   # S17: reporte de negocio por cliente
app.include_router(estado.router)    # CLIP-84: estado de la operación (pie de la barra lateral)
app.include_router(directos.router)  # CLIP-88: directos en vivo (épica L1)
app.include_router(maquina.router)   # CLIP-178: apagar la máquina de la nube


@app.get("/health")
def health():
    return {"ok": True}
