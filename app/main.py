import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.db.oracle import setup_schema
from app.routers import admin, chat, documents

app = FastAPI(title="Agent Policies API — Oracle LangChain")

_origins = [o.strip() for o in settings.ALLOWED_ORIGINS.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["X-API-Key", "X-User-Id", "X-Service-Key", "Content-Type"],
)

app.include_router(admin.router, prefix="/admin")
app.include_router(documents.router, prefix="/tenants")
app.include_router(chat.router, prefix="/tenants")


@app.on_event("startup")
def on_startup() -> None:
    setup_schema()


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
