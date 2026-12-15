from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class ColumnProfile(BaseModel):
    name: str
    dtype: str
    nullable: bool = True
    null_count: int = 0
    null_pct: float = 0.0
    distinct_count: int = 0
    min_value: Any = None
    max_value: Any = None
    mean_value: float | None = None
    sample_values: list[Any] = Field(default_factory=list)


class TableInfo(BaseModel):
    name: str
    dataset_group: str = "custom"
    description: str = ""
    row_count: int
    column_count: int
    columns: list[ColumnProfile]
    created_at: str


class TablePreview(BaseModel):
    table_name: str
    columns: list[str]
    rows: list[dict[str, Any]]
    total_rows: int


class KnowledgeChunk(BaseModel):
    id: str
    source_type: Literal["schema", "glossary", "few_shot"]
    title: str
    content: str
    table_name: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class RetrievedContext(BaseModel):
    chunk_id: str
    source_type: Literal["schema", "glossary", "few_shot"]
    title: str
    content: str
    table_name: str | None = None
    rrf_score: float
    vector_score: float
    lexical_score: float


class KnowledgeCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=160)
    content: str = Field(..., min_length=5, max_length=12000)
    table_name: str | None = None


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    top_k: int = Field(default=6, ge=1, le=20)
    source_type: Literal["schema", "glossary", "few_shot"] | None = None


class PipelineStep(BaseModel):
    name: str
    status: Literal["completed", "repaired", "skipped", "failed"]
    duration_ms: float
    detail: str


class ChartSeries(BaseModel):
    key: str
    label: str
    color: str | None = None


class ChartConfig(BaseModel):
    chart_type: Literal["kpi", "bar", "grouped_bar", "line", "area", "pie", "scatter", "table"]
    title: str
    x_key: str | None = None
    y_keys: list[ChartSeries] = Field(default_factory=list)
    value_format: Literal["number", "currency", "percent", "text"] = "number"
    kpi_cards: list[dict[str, Any]] = Field(default_factory=list)


class AnalyzeRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)
    dataset_group: str | None = None
    table_names: list[str] | None = None
    conversation_history: list[dict[str, str]] = Field(default_factory=list)
    top_k_rag: int = Field(default=6, ge=2, le=15)


class CustomSQLRequest(BaseModel):
    sql: str = Field(..., min_length=5, max_length=8000)
    question: str = "Custom SQL Query"


class VerifyQueryRequest(BaseModel):
    query_id: str
    question: str
    sql: str
    table_name: str | None = None


class AnalyzeResponse(BaseModel):
    query_id: str
    question: str
    provider_used: str
    sql: str
    sql_repaired: bool = False
    repair_attempts: int = 0
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    truncated: bool = False
    chart: ChartConfig
    insight: str
    key_findings: list[str] = Field(default_factory=list)
    follow_up_questions: list[str] = Field(default_factory=list)
    retrieved_context: list[RetrievedContext] = Field(default_factory=list)
    pipeline_steps: list[PipelineStep] = Field(default_factory=list)
    total_latency_ms: float
    created_at: str


class QueryHistoryItem(BaseModel):
    query_id: str
    question: str
    sql: str
    row_count: int
    chart_type: str
    provider_used: str
    verified: bool = False
    created_at: str


class SettingsUpdateRequest(BaseModel):
    llm_provider: Literal["auto", "openai", "gemini", "ollama", "local"]
    openai_api_key: str | None = None
    openai_model: str | None = None
    openai_embedding_model: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str | None = None
    gemini_embedding_model: str | None = None
    ollama_base_url: str | None = None
    ollama_model: str | None = None
    ollama_embedding_model: str | None = None


class SettingsResponse(BaseModel):
    llm_provider: str
    resolved_provider: str
    active_model_label: str
    has_openai_key: bool
    has_gemini_key: bool
    openai_model: str
    openai_embedding_model: str
    gemini_model: str
    gemini_embedding_model: str
    ollama_base_url: str
    ollama_model: str
    ollama_embedding_model: str
