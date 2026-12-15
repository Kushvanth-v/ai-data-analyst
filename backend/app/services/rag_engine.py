from __future__ import annotations

import json
import math
import re
import sqlite3
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import numpy as np
from sklearn.feature_extraction.text import HashingVectorizer

from app.config import settings
from app.models.schemas import KnowledgeChunk, RetrievedContext, TableInfo

# Deterministic 640-dim hybrid n-gram embedder (384 word + 256 char_wb)
_WORD_VECTORIZER = HashingVectorizer(
    n_features=384,
    ngram_range=(1, 2),
    alternate_sign=False,
    norm=None,
    lowercase=True,
)
_CHAR_VECTORIZER = HashingVectorizer(
    n_features=256,
    analyzer="char_wb",
    ngram_range=(3, 5),
    alternate_sign=False,
    norm=None,
    lowercase=True,
)


def _tokenize(text: str) -> list[str]:
    # Split camelCase/snake_case cleanly so "monthly_recurring_revenue" matches "monthly recurring revenue"
    expanded = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    expanded = expanded.replace("_", " ")
    return re.findall(r"[a-z0-9]+", expanded.lower())


def local_embed(text: str) -> list[float]:
    """Generate a normalized 640-dim dense vector locally without external API calls."""
    normalized_text = text.replace("_", " ")
    w_vec = _WORD_VECTORIZER.transform([normalized_text]).toarray()[0]
    c_vec = _CHAR_VECTORIZER.transform([normalized_text]).toarray()[0]
    combined = np.concatenate([w_vec * 1.4, c_vec * 0.8]).astype(np.float32)
    norm = float(np.linalg.norm(combined))
    if norm > 0:
        combined /= norm
    return combined.tolist()


def external_embed(text: str) -> tuple[list[float], str]:
    """Try configured LLM embedding model; fall back cleanly to local 640-dim embeddings."""
    provider = settings.resolved_provider()
    try:
        if provider == "openai" and settings.openai_api_key:
            from openai import OpenAI

            client = OpenAI(api_key=settings.openai_api_key)
            resp = client.embeddings.create(model=settings.openai_embedding_model, input=text[:8000])
            return list(resp.data[0].embedding), f"openai:{settings.openai_embedding_model}"

        if provider == "gemini" and settings.gemini_api_key:
            from google import genai

            client = genai.Client(api_key=settings.gemini_api_key)
            resp = client.models.embed_content(model=settings.gemini_embedding_model, contents=text[:8000])
            vec = list(resp.embeddings[0].values)
            return vec, f"gemini:{settings.gemini_embedding_model}"

        if provider == "ollama":
            from openai import OpenAI

            client = OpenAI(base_url=settings.ollama_base_url, api_key="ollama")
            resp = client.embeddings.create(model=settings.ollama_embedding_model, input=text[:8000])
            return list(resp.data[0].embedding), f"ollama:{settings.ollama_embedding_model}"
    except Exception:
        pass

    return local_embed(text), "local:hashing-640d"


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom == 0.0:
        return 0.0
    return float(np.dot(va, vb) / denom)


def chunk_text(text: str, max_chars: int = 750, overlap: int = 120) -> list[str]:
    """Split markdown/glossary text along paragraph/sentence boundaries."""
    cleaned = text.strip()
    if len(cleaned) <= max_chars:
        return [cleaned] if cleaned else []

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", cleaned) if p.strip()]
    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        if len(current) + len(para) + 2 <= max_chars:
            current = f"{current}\n\n{para}".strip()
        else:
            if current:
                chunks.append(current)
            if len(para) <= max_chars:
                current = para
            else:
                start = 0
                while start < len(para):
                    end = min(len(para), start + max_chars)
                    chunks.append(para[start:end].strip())
                    if end == len(para):
                        break
                    start = max(0, end - overlap)
                current = ""
    if current:
        chunks.append(current)
    return chunks


class HybridRAGEngine:
    """SQLite-backed Hybrid RAG engine combining Dense Vector Cosine + BM25 via Reciprocal Rank Fusion."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or (settings.data_dir / "rag_store.db")
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS rag_chunks (
                    id TEXT PRIMARY KEY,
                    source_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    table_name TEXT,
                    metadata_json TEXT NOT NULL,
                    embedding_json TEXT NOT NULL,
                    local_embedding_json TEXT NOT NULL,
                    embed_model TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def upsert_chunk(
        self,
        chunk_id: str,
        source_type: Literal["schema", "glossary", "few_shot"],
        title: str,
        content: str,
        table_name: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> KnowledgeChunk:
        full_text = f"{title}\n{content}"
        ext_vec, embed_model = external_embed(full_text)
        loc_vec = ext_vec if embed_model.startswith("local:") else local_embed(full_text)
        now = datetime.now(timezone.utc).isoformat()
        meta_json = json.dumps(metadata or {})

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO rag_chunks (
                    id, source_type, title, content, table_name,
                    metadata_json, embedding_json, local_embedding_json, embed_model, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    source_type=excluded.source_type,
                    title=excluded.title,
                    content=excluded.content,
                    table_name=excluded.table_name,
                    metadata_json=excluded.metadata_json,
                    embedding_json=excluded.embedding_json,
                    local_embedding_json=excluded.local_embedding_json,
                    embed_model=excluded.embed_model,
                    created_at=excluded.created_at
                """,
                (
                    chunk_id,
                    source_type,
                    title,
                    content,
                    table_name,
                    meta_json,
                    json.dumps(ext_vec),
                    json.dumps(loc_vec),
                    embed_model,
                    now,
                ),
            )
            conn.commit()

        return KnowledgeChunk(
            id=chunk_id,
            source_type=source_type,
            title=title,
            content=content,
            table_name=table_name,
            metadata=metadata or {},
            created_at=now,
        )

    def index_table_schema(self, table: TableInfo) -> KnowledgeChunk:
        """Index rich DuckDB table schema, column stats, and sample values into RAG."""
        col_lines: list[str] = []
        for c in table.columns:
            stats_parts = [f"type={c.dtype}", f"distinct={c.distinct_count}", f"nulls={c.null_pct}%"]
            if c.min_value is not None and c.max_value is not None:
                stats_parts.append(f"range=[{c.min_value} .. {c.max_value}]")
            if c.mean_value is not None:
                stats_parts.append(f"mean={c.mean_value}")
            if c.sample_values:
                samples_str = ", ".join(repr(s) for s in c.sample_values[:12])
                stats_parts.append(f"values=[{samples_str}]")
            col_lines.append(f"- {c.name}: " + "; ".join(stats_parts))

        desc = table.description or f"Analytical table `{table.name}` in dataset group `{table.dataset_group}`."
        content = (
            f"Table `{table.name}` ({table.row_count} rows, {table.column_count} columns).\n"
            f"Description: {desc}\n"
            f"Columns:\n" + "\n".join(col_lines)
        )
        return self.upsert_chunk(
            chunk_id=f"schema::{table.name}",
            source_type="schema",
            title=f"Schema: {table.name}",
            content=content,
            table_name=table.name,
            metadata={"dataset_group": table.dataset_group, "row_count": table.row_count},
        )

    def add_glossary_document(
        self,
        title: str,
        content: str,
        table_name: str | None = None,
        doc_key: str | None = None,
    ) -> list[KnowledgeChunk]:
        chunks = chunk_text(content)
        base_id = doc_key or str(uuid.uuid4())[:10]
        created: list[KnowledgeChunk] = []
        for idx, text_piece in enumerate(chunks):
            chunk_title = title if len(chunks) == 1 else f"{title} (Part {idx + 1}/{len(chunks)})"
            created.append(
                self.upsert_chunk(
                    chunk_id=f"glossary::{base_id}::{idx}",
                    source_type="glossary",
                    title=chunk_title,
                    content=text_piece,
                    table_name=table_name,
                    metadata={"doc_key": base_id, "part": idx + 1, "total_parts": len(chunks)},
                )
            )
        return created

    def add_few_shot_example(
        self,
        question: str,
        sql: str,
        table_name: str | None = None,
        example_id: str | None = None,
    ) -> KnowledgeChunk:
        eid = example_id or str(uuid.uuid4())[:10]
        content = f"Natural Language Question: {question}\nVerified DuckDB SQL:\n{sql}"
        return self.upsert_chunk(
            chunk_id=f"few_shot::{eid}",
            source_type="few_shot",
            title=f"Verified Query: {question[:72]}",
            content=content,
            table_name=table_name,
            metadata={"question": question, "sql": sql},
        )

    def list_chunks(self, source_type: str | None = None) -> list[KnowledgeChunk]:
        with sqlite3.connect(self.db_path) as conn:
            if source_type:
                rows = conn.execute(
                    """
                    SELECT id, source_type, title, content, table_name, metadata_json, created_at
                    FROM rag_chunks WHERE source_type = ? ORDER BY created_at DESC
                    """,
                    (source_type,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, source_type, title, content, table_name, metadata_json, created_at
                    FROM rag_chunks ORDER BY source_type, created_at DESC
                    """
                ).fetchall()

        return [
            KnowledgeChunk(
                id=r[0],
                source_type=r[1],  # type: ignore[arg-type]
                title=r[2],
                content=r[3],
                table_name=r[4],
                metadata=json.loads(r[5]),
                created_at=r[6],
            )
            for r in rows
        ]

    def delete_chunk(self, chunk_id: str) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM rag_chunks WHERE id = ?", (chunk_id,))
            conn.commit()

    def delete_by_table(self, table_name: str) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM rag_chunks WHERE table_name = ?", (table_name,))
            conn.commit()

    def clear_source_type(self, source_type: str) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM rag_chunks WHERE source_type = ?", (source_type,))
            conn.commit()

    def retrieve(
        self,
        query: str,
        top_k: int = 6,
        source_type: str | None = None,
        table_names: list[str] | None = None,
    ) -> list[RetrievedContext]:
        """Hybrid retrieval: Dense Cosine Similarity + BM25 Lexical Score fused via Reciprocal Rank Fusion."""
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT id, source_type, title, content, table_name,
                       embedding_json, local_embedding_json, embed_model
                FROM rag_chunks
                """
            ).fetchall()

        if not rows:
            return []

        filtered_rows = []
        for r in rows:
            if source_type and r[1] != source_type:
                continue
            if table_names and r[4] and r[4] not in table_names:
                continue
            filtered_rows.append(r)

        if not filtered_rows:
            filtered_rows = rows

        query_ext_vec, query_embed_model = external_embed(query)
        query_local_vec = (
            query_ext_vec if query_embed_model.startswith("local:") else local_embed(query)
        )

        # BM25 preparation
        query_tokens = _tokenize(query)
        doc_tokens_list = [_tokenize(f"{r[2]} {r[3]}") for r in filtered_rows]
        n_docs = len(doc_tokens_list)
        avg_dl = sum(len(dt) for dt in doc_tokens_list) / max(n_docs, 1)

        df_counts: Counter[str] = Counter()
        for dt in doc_tokens_list:
            for tok in set(dt):
                df_counts[tok] += 1

        k1, b = 1.5, 0.75
        bm25_scores: list[float] = []
        vec_scores: list[float] = []

        for idx, r in enumerate(filtered_rows):
            # Dense vector score (match embedding space; fall back safely to local 640-d vector)
            stored_model = r[7]
            if stored_model == query_embed_model:
                doc_vec = json.loads(r[5])
                v_score = cosine_similarity(query_ext_vec, doc_vec)
            else:
                doc_vec = json.loads(r[6])
                v_score = cosine_similarity(query_local_vec, doc_vec)
            vec_scores.append(max(0.0, v_score))

            # BM25 score
            dt = doc_tokens_list[idx]
            dl = len(dt) or 1
            tf = Counter(dt)
            b_score = 0.0
            for q_tok in query_tokens:
                if q_tok not in tf:
                    continue
                df = df_counts[q_tok]
                idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                freq = tf[q_tok]
                b_score += idf * ((freq * (k1 + 1.0)) / (freq + k1 * (1.0 - b + b * (dl / avg_dl))))
            bm25_scores.append(b_score)

        # Normalize BM25 to [0, 1] for display while using exact rank for RRF
        max_bm25 = max(bm25_scores) if bm25_scores else 0.0

        vec_order = sorted(range(n_docs), key=lambda i: vec_scores[i], reverse=True)
        bm25_order = sorted(range(n_docs), key=lambda i: bm25_scores[i], reverse=True)

        vec_rank = {idx: rank + 1 for rank, idx in enumerate(vec_order)}
        bm25_rank = {idx: rank + 1 for rank, idx in enumerate(bm25_order)}

        rrf_k = 60.0
        results: list[RetrievedContext] = []
        for idx, r in enumerate(filtered_rows):
            rrf = (1.0 / (rrf_k + vec_rank[idx])) + (1.0 / (rrf_k + bm25_rank[idx]))
            # Lightly prioritize schema chunks when query mentions table/column tokens directly
            if r[1] == "schema":
                rrf *= 1.05
            results.append(
                RetrievedContext(
                    chunk_id=r[0],
                    source_type=r[1],  # type: ignore[arg-type]
                    title=r[2],
                    content=r[3],
                    table_name=r[4],
                    rrf_score=round(rrf, 5),
                    vector_score=round(vec_scores[idx], 4),
                    lexical_score=round((bm25_scores[idx] / max_bm25) if max_bm25 > 0 else 0.0, 4),
                )
            )

        results.sort(key=lambda item: item.rrf_score, reverse=True)
        return results[:top_k]

    def reindex_all(self) -> int:
        """Re-compute embeddings for all chunks when the user changes embedding providers."""
        chunks = self.list_chunks()
        for ch in chunks:
            self.upsert_chunk(
                chunk_id=ch.id,
                source_type=ch.source_type,
                title=ch.title,
                content=ch.content,
                table_name=ch.table_name,
                metadata=ch.metadata,
            )
        return len(chunks)


rag_engine = HybridRAGEngine()
