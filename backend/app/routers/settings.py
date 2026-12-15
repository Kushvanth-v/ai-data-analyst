from __future__ import annotations

from fastapi import APIRouter

from app.config import settings
from app.models.schemas import SettingsResponse, SettingsUpdateRequest
from app.services.rag_engine import rag_engine

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _snapshot() -> SettingsResponse:
    return SettingsResponse(
        llm_provider=settings.llm_provider,
        resolved_provider=settings.resolved_provider(),
        active_model_label=settings.active_model_label(),
        has_openai_key=bool(settings.openai_api_key),
        has_gemini_key=bool(settings.gemini_api_key),
        openai_model=settings.openai_model,
        openai_embedding_model=settings.openai_embedding_model,
        gemini_model=settings.gemini_model,
        gemini_embedding_model=settings.gemini_embedding_model,
        ollama_base_url=settings.ollama_base_url,
        ollama_model=settings.ollama_model,
        ollama_embedding_model=settings.ollama_embedding_model,
    )


@router.get("", response_model=SettingsResponse)
def get_settings() -> SettingsResponse:
    return _snapshot()


@router.put("", response_model=SettingsResponse)
def update_settings(req: SettingsUpdateRequest) -> SettingsResponse:
    settings.llm_provider = req.llm_provider
    if req.openai_api_key is not None and req.openai_api_key.strip():
        settings.openai_api_key = req.openai_api_key.strip()
    if req.openai_model:
        settings.openai_model = req.openai_model.strip()
    if req.openai_embedding_model:
        settings.openai_embedding_model = req.openai_embedding_model.strip()

    if req.gemini_api_key is not None and req.gemini_api_key.strip():
        settings.gemini_api_key = req.gemini_api_key.strip()
    if req.gemini_model:
        settings.gemini_model = req.gemini_model.strip()
    if req.gemini_embedding_model:
        settings.gemini_embedding_model = req.gemini_embedding_model.strip()

    if req.ollama_base_url:
        settings.ollama_base_url = req.ollama_base_url.strip()
    if req.ollama_model:
        settings.ollama_model = req.ollama_model.strip()
    if req.ollama_embedding_model:
        settings.ollama_embedding_model = req.ollama_embedding_model.strip()

    rag_engine.reindex_all()
    return _snapshot()
