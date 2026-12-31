import logging
import threading
from contextlib import asynccontextmanager

import anyio.to_thread
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import config, db
from app.channels import telegram_bot
from app.migrate import migrate
from app.web import chat, manage, panel

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # las URL de Telegram llevan el token
STATIC = config.ROOT / "app" / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    if config.get("AUTO_MIGRATE", "1") == "1":
        migrate()
    # Cada respuesta del modelo ocupa un hilo mientras espera; con los 40 de fábrica se forman colas.
    anyio.to_thread.current_default_thread_limiter().total_tokens = int(config.get("WEB_THREADS", "200"))
    stop = threading.Event()
    telegram_bot.start(stop)
    yield
    stop.set()
    db.close_pools()


app = FastAPI(title="Agentes para talleres", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(chat.router)
app.include_router(panel.router)
app.include_router(manage.router)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/panel")
def panel_page():
    return FileResponse(STATIC / "panel.html")


@app.get("/t/{slug}")
def chat_page(slug: str):
    if slug not in {w["slug"] for w in db.public_workshops()}:
        raise HTTPException(404, "Taller no encontrado")
    return FileResponse(STATIC / "chat.html")
