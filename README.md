# DataMind AI — Natural Language Data Analyst (RAG + LLMs + FastAPI)

An end-to-end **AI Data Analyst** built for production AI Engineering workflows: ask natural language questions over CSV, Excel, JSON, or multi-table analytical datasets and receive **AST-guarded DuckDB SQL**, **interactive visualizations**, **RAG context provenance**, and **grounded executive insights**.

## Architecture

```mermaid
flowchart LR
    U[User Question] --> RAG[Hybrid RAG Engine: Dense Cosine + BM25 RRF]
    RAG --> |Schemas + Glossary + Few-Shot SQL| LLM[LLM / Local Semantic Synthesizer]
    LLM --> |Candidate SQL| AST[sqlglot Read-Only AST Guard]
    AST --> |Safe SELECT| DB[(DuckDB Engine)]
    DB --> |Execution Error| REPAIR[Self-Healing SQL Repair Loop]
    REPAIR --> AST
    DB --> |Rows + Grounding Stats| VIZ[Chart Recommender + Grounded Narrative]
    VIZ --> UI[React + Recharts Studio UI]
```

## Key AI Engineering Features

1. **Hybrid RAG Pipeline (`backend/app/services/rag_engine.py`)**:
   - Auto-profiles and indexes DuckDB table schemas (column types, null rates, distinct counts, min/max/mean, sample values).
   - Indexes uploaded Business Glossaries / KPI definitions (`.md` / `.txt`) with overlap chunking.
   - **Verified Few-Shot Memory**: Users can click **Verify & Teach RAG** on accurate answers to store `(question, sql)` pairs into the RAG index for future retrieval.
   - Combines **Dense Vector Cosine Similarity** (OpenAI / Gemini / Ollama embeddings, or deterministic 640-dim local hashing embeddings) with **BM25 Lexical Scoring**, fused via **Reciprocal Rank Fusion (RRF)**.

2. **Safe Text-to-SQL & Self-Correction (`backend/app/services/data_engine.py`, `llm_orchestrator.py`)**:
   - Uses `sqlglot` AST parsing to enforce single read-only `SELECT` statements and block mutations (`DROP`, `DELETE`, `INSERT`, `COPY`, `PRAGMA`, system file readers).
   - Includes an automatic **2-step SQL self-repair loop** that feeds DuckDB execution errors back to the LLM.
   - Works **out-of-the-box without an API key** via the built-in Local Semantic SQL Engine, and seamlessly upgrades to **OpenAI**, **Google Gemini**, or **Ollama** via `.env` or the in-app Settings modal.

3. **Zero-Hallucination Grounded Insights & Interactive Studio UI (`frontend/`)**:
   - Computes exact aggregate metrics from DuckDB result sets before narrative generation.
   - Automatically selects optimal **Recharts** visualizations (`KPI Cards`, `Area`, `Line`, `Bar`, `Grouped Bar`, `Pie`, `Scatter`, `Table`) with live chart-type switching and CSV export.
   - Transparent **RAG Context Inspector** showing RRF, Vector, and BM25 scores per retrieved chunk, plus an editable **SQL Workbench**.

## Quick Start (Windows)

### Option 1: Single-command launch (FastAPI serving built UI)
```powershell
.\start.ps1
```
Then open `http://localhost:8000` (API docs at `http://localhost:8000/docs`).

### Option 2: Separate Backend & Frontend Dev Servers
**Backend:**
```powershell
cd backend
..\.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

**Frontend:**
```powershell
cd frontend
npm.cmd run dev
```

## Deploying the Backend to Render

The repository root `requirements.txt` includes the backend dependencies. Build the frontend as part of the Render build so the FastAPI app can serve the UI at `/`:

```text
pip install -r requirements.txt && npm --prefix frontend ci && npm --prefix frontend run build
```

Set the start command to:

```text
uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port $PORT
```

## Running Tests
```powershell
.\.venv\Scripts\pytest.exe backend\tests -v
```
