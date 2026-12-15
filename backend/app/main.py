from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import ROOT_DIR, settings
from app.routers import analyze, datasets, knowledge, settings as settings_router
from app.services.data_engine import data_engine
from app.services.sample_data import load_saas_sample_dataset


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Auto-seed a rich SaaS dataset on first boot so the UI is immediately interactive
    if not data_engine.list_tables():
        load_saas_sample_dataset()
    yield


app = FastAPI(
    title="DataMind AI — Natural Language Data Analyst",
    description="Hybrid RAG + LLM Text-to-SQL + DuckDB Analytical Engine",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(datasets.router)
app.include_router(knowledge.router)
app.include_router(analyze.router)
app.include_router(settings_router.router)


@app.get("/api/health")
def healthcheck() -> dict:
    return {
        "status": "ok",
        "provider": settings.resolved_provider(),
        "model_label": settings.active_model_label(),
        "tables_count": len(data_engine.list_tables()),
    }


FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")
