from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.models.schemas import TableInfo, TablePreview
from app.services.data_engine import data_engine
from app.services.rag_engine import rag_engine
from app.services.sample_data import load_ecommerce_sample_dataset, load_saas_sample_dataset

router = APIRouter(prefix="/api/datasets", tags=["datasets"])


@router.get("/tables", response_model=list[TableInfo])
def list_tables() -> list[TableInfo]:
    return data_engine.list_tables()


@router.post("/upload", response_model=list[TableInfo])
async def upload_dataset(
    file: UploadFile = File(...),
    dataset_group: str = Form("uploaded"),
    description: str = Form(""),
) -> list[TableInfo]:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename.")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    try:
        tables = data_engine.ingest_file(
            filename=file.filename,
            content=content,
            dataset_group=dataset_group,
            description=description,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to ingest dataset: {exc}") from exc

    for table in tables:
        rag_engine.index_table_schema(table)
    return tables


@router.post("/sample/{sample_name}")
def load_sample(sample_name: str, replace_existing: bool = True) -> dict:
    key = sample_name.lower().strip()
    if key not in {"saas", "ecommerce"}:
        raise HTTPException(status_code=404, detail="Sample dataset must be 'saas' or 'ecommerce'.")

    if replace_existing:
        for grp in ("saas_analytics", "ecommerce_analytics"):
            removed = data_engine.clear_dataset_group(grp)
            for t in removed:
                rag_engine.delete_by_table(t)
        rag_engine.clear_source_type("glossary")
        rag_engine.clear_source_type("few_shot")

    if key == "saas":
        return load_saas_sample_dataset()
    return load_ecommerce_sample_dataset()


@router.get("/tables/{table_name}/preview", response_model=TablePreview)
def preview_table(table_name: str, limit: int = 50) -> TablePreview:
    try:
        return data_engine.preview_table(table_name, limit=limit)
    except Exception as exc:
        raise HTTPException(status_code=404, detail=f"Table '{table_name}' not found: {exc}") from exc


@router.delete("/tables/{table_name}")
def delete_table(table_name: str) -> dict:
    data_engine.delete_table(table_name)
    rag_engine.delete_by_table(table_name)
    return {"deleted": table_name}
