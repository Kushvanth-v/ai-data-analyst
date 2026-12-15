from __future__ import annotations

import csv
import io

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.models.schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    CustomSQLRequest,
    QueryHistoryItem,
    VerifyQueryRequest,
)
from app.services.data_engine import data_engine
from app.services.llm_orchestrator import orchestrator
from app.services.rag_engine import rag_engine

router = APIRouter(prefix="/api/analyze", tags=["analyze"])


@router.post("/query", response_model=AnalyzeResponse)
def analyze_question(req: AnalyzeRequest) -> AnalyzeResponse:
    try:
        return orchestrator.analyze(
            question=req.question,
            table_names=req.table_names,
            conversation_history=req.conversation_history,
            top_k_rag=req.top_k_rag,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Analysis failed: {exc}") from exc


@router.post("/sql", response_model=AnalyzeResponse)
def run_custom_sql(req: CustomSQLRequest) -> AnalyzeResponse:
    try:
        return orchestrator.run_custom_sql(sql=req.sql, question=req.question)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"SQL execution failed: {exc}") from exc


@router.post("/verify")
def verify_and_memorize(req: VerifyQueryRequest) -> dict:
    chunk = rag_engine.add_few_shot_example(
        question=req.question,
        sql=req.sql,
        table_name=req.table_name,
        example_id=req.query_id,
    )
    orchestrator.mark_verified(req.query_id)
    return {"verified": True, "chunk_id": chunk.id}


@router.get("/history", response_model=list[QueryHistoryItem])
def get_history(limit: int = 25) -> list[QueryHistoryItem]:
    return orchestrator.list_history(limit=limit)


@router.post("/export-csv")
def export_csv(req: CustomSQLRequest) -> StreamingResponse:
    try:
        _, cols, rows, _ = data_engine.execute_sql(req.sql, max_rows=5000)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=cols)
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=datamind_export.csv"},
    )
