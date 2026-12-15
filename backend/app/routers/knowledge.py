from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.models.schemas import (
    KnowledgeChunk,
    KnowledgeCreateRequest,
    KnowledgeSearchRequest,
    RetrievedContext,
)
from app.services.rag_engine import rag_engine

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


@router.get("/chunks", response_model=list[KnowledgeChunk])
def list_chunks(source_type: str | None = None) -> list[KnowledgeChunk]:
    return rag_engine.list_chunks(source_type=source_type)


@router.post("/glossary", response_model=list[KnowledgeChunk])
def add_glossary_entry(req: KnowledgeCreateRequest) -> list[KnowledgeChunk]:
    return rag_engine.add_glossary_document(
        title=req.title,
        content=req.content,
        table_name=req.table_name,
    )


@router.post("/upload", response_model=list[KnowledgeChunk])
async def upload_knowledge_doc(
    file: UploadFile = File(...),
    table_name: str | None = Form(None),
) -> list[KnowledgeChunk]:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename.")
    raw = await file.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1", errors="ignore")
    if not text.strip():
        raise HTTPException(status_code=400, detail="Uploaded document has no readable text.")
    return rag_engine.add_glossary_document(
        title=file.filename,
        content=text,
        table_name=table_name or None,
    )


@router.post("/search", response_model=list[RetrievedContext])
def search_knowledge(req: KnowledgeSearchRequest) -> list[RetrievedContext]:
    return rag_engine.retrieve(
        query=req.query,
        top_k=req.top_k,
        source_type=req.source_type,
    )


@router.delete("/chunks/{chunk_id:path}")
def delete_chunk(chunk_id: str) -> dict:
    rag_engine.delete_chunk(chunk_id)
    return {"deleted": chunk_id}
