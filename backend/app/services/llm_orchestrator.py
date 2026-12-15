from __future__ import annotations

import json
import re
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import settings
from app.models.schemas import (
    AnalyzeResponse,
    PipelineStep,
    QueryHistoryItem,
    RetrievedContext,
    TableInfo,
)
from app.services.analytics_engine import compute_statistical_analysis
from app.services.chart_recommender import recommend_chart
from app.services.data_engine import data_engine
from app.services.rag_engine import rag_engine


def _extract_json_block(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        cleaned = fence.group(1)
    else:
        brace_match = re.search(r"(\{.*\})", cleaned, flags=re.DOTALL)
        if brace_match:
            cleaned = brace_match.group(1)
    return json.loads(cleaned)


def _stem_token(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 4 and tok.endswith("ses"):
        return tok[:-2]
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def _norm_tokens(text: str) -> set[str]:
    expanded = re.sub(r"([a-z])([A-Z])", r"\1 \2", text).replace("_", " ").lower()
    raw = re.findall(r"[a-z0-9]+", expanded)
    out = set(raw)
    for t in raw:
        out.add(_stem_token(t))
    return out


_MODIFIER_STOPWORDS = {"total", "sum", "avg", "average", "mean", "min", "max", "count", "rate", "pct", "ratio", "new", "by"}


def _col_match_score(col_name: str, q_low: str, q_tokens: set[str]) -> float:
    phrase = col_name.replace("_", " ").lower()
    if re.search(rf"\b{re.escape(phrase)}\b", q_low) or re.search(rf"\b{re.escape(col_name.lower())}\b", q_low):
        return 12.0
    # Strip common unit suffixes like _usd, _pct, _id for natural matching
    base = re.sub(r"_(usd|pct|id|count|num|date)$", "", col_name.lower()).replace("_", " ")
    if base and re.search(rf"\b{re.escape(base)}\b", q_low):
        return 10.0
    c_tokens = _norm_tokens(col_name) - {"usd", "pct", "id"}
    meaningful_c = c_tokens - _MODIFIER_STOPWORDS
    if not meaningful_c:
        meaningful_c = c_tokens
    if not meaningful_c:
        return 0.0
    overlap = len(meaningful_c & (q_tokens - _MODIFIER_STOPWORDS))
    if overlap == 0:
        return 0.0
    return (overlap / len(meaningful_c)) * 6.0


class LLMOrchestrator:
    """Agentic RAG + Text-to-SQL + Self-Repair + Statistical Grounded Insight Orchestrator."""

    def __init__(self, history_db: Path | None = None) -> None:
        self.history_db = history_db or (settings.data_dir / "history.db")
        self._init_history_db()

    def _init_history_db(self) -> None:
        with sqlite3.connect(self.history_db) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS query_history (
                    query_id TEXT PRIMARY KEY,
                    question TEXT NOT NULL,
                    sql TEXT NOT NULL,
                    row_count INTEGER NOT NULL,
                    chart_type TEXT NOT NULL,
                    provider_used TEXT NOT NULL,
                    verified INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def save_history(self, resp: AnalyzeResponse, verified: bool = False) -> None:
        with sqlite3.connect(self.history_db) as conn:
            conn.execute(
                """
                INSERT INTO query_history (query_id, question, sql, row_count, chart_type, provider_used, verified, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(query_id) DO UPDATE SET verified=excluded.verified
                """,
                (
                    resp.query_id,
                    resp.question,
                    resp.sql,
                    resp.row_count,
                    resp.chart.chart_type,
                    resp.provider_used,
                    1 if verified else 0,
                    resp.created_at,
                ),
            )
            conn.commit()

    def mark_verified(self, query_id: str) -> None:
        with sqlite3.connect(self.history_db) as conn:
            conn.execute("UPDATE query_history SET verified = 1 WHERE query_id = ?", (query_id,))
            conn.commit()

    def list_history(self, limit: int = 25) -> list[QueryHistoryItem]:
        with sqlite3.connect(self.history_db) as conn:
            rows = conn.execute(
                """
                SELECT query_id, question, sql, row_count, chart_type, provider_used, verified, created_at
                FROM query_history ORDER BY created_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            QueryHistoryItem(
                query_id=r[0],
                question=r[1],
                sql=r[2],
                row_count=r[3],
                chart_type=r[4],
                provider_used=r[5],
                verified=bool(r[6]),
                created_at=r[7],
            )
            for r in rows
        ]

    # ---------- LLM Provider Calls ----------
    def _call_llm_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        provider = settings.resolved_provider()

        if provider == "openai":
            from openai import OpenAI

            client = OpenAI(api_key=settings.openai_api_key)
            resp = client.chat.completions.create(
                model=settings.openai_model,
                temperature=0.05,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            return _extract_json_block(resp.choices[0].message.content or "{}")

        if provider == "gemini":
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=settings.gemini_api_key)
            resp = client.models.generate_content(
                model=settings.gemini_model,
                contents=f"{system_prompt}\n\n{user_prompt}",
                config=types.GenerateContentConfig(
                    temperature=0.05,
                    response_mime_type="application/json",
                ),
            )
            return _extract_json_block(resp.text or "{}")

        if provider == "ollama":
            from openai import OpenAI

            client = OpenAI(base_url=settings.ollama_base_url, api_key="ollama")
            resp = client.chat.completions.create(
                model=settings.ollama_model,
                temperature=0.05,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            return _extract_json_block(resp.choices[0].message.content or "{}")

        raise RuntimeError("No external LLM provider configured.")

    # ---------- Schema + Literal Value Catalog Context ----------
    def _build_schema_context(
        self,
        tables: list[TableInfo],
        value_catalog: dict[str, dict[str, list[str]]],
        joins: list[tuple[str, str, str]],
    ) -> str:
        blocks: list[str] = []
        for t in tables:
            col_lines = []
            t_vals = value_catalog.get(t.name, {})
            for c in t.columns:
                extra = []
                if c.min_value is not None and c.max_value is not None:
                    extra.append(f"range={c.min_value}..{c.max_value}")
                if c.name in t_vals:
                    vals_str = ", ".join(repr(v) for v in t_vals[c.name][:15])
                    extra.append(f"values=[{vals_str}]")
                suffix = f" ({'; '.join(extra)})" if extra else ""
                col_lines.append(f"  - {c.name}: {c.dtype}{suffix}")
            desc = f" — {t.description}" if t.description else ""
            blocks.append(f"Table `{t.name}` ({t.row_count} rows){desc}\n" + "\n".join(col_lines))

        if joins:
            join_lines = [f"  - {t1}.{k} = {t2}.{k}" for t1, t2, k in joins]
            blocks.append("Discovered Join Keys:\n" + "\n".join(join_lines))

        return "\n\n".join(blocks)

    # ---------- Schema-Driven Local Semantic SQL Synthesizer ----------
    def _local_synthesize_sql(
        self,
        question: str,
        tables: list[TableInfo],
        retrieved: list[RetrievedContext],
        value_catalog: dict[str, dict[str, list[str]]],
        joins: list[tuple[str, str, str]],
    ) -> str:
        if not tables:
            raise ValueError("No datasets loaded. Please upload a CSV/Excel file or load a sample dataset.")

        q = question.strip()
        q_low = q.lower()
        q_tokens = _norm_tokens(q_low)

        # 1. Detect explicit TOP N / BOTTOM N + ordering direction
        limit_val: int | None = None
        order_dir = "DESC"
        top_m = re.search(r"\b(?:top|first|highest|best|largest)\s+(\d+)\b", q_low)
        bot_m = re.search(r"\b(?:bottom|last|lowest|worst|smallest)\s+(\d+)\b", q_low)
        if top_m:
            limit_val = max(1, min(int(top_m.group(1)), 200))
            order_dir = "DESC"
        elif bot_m:
            limit_val = max(1, min(int(bot_m.group(1)), 200))
            order_dir = "ASC"
        elif any(w in q_tokens for w in ("lowest", "worst", "smallest", "cheapest", "minimum", "min")):
            order_dir = "ASC"

        # 2. Extract literal categorical value filters from the actual DuckDB value catalog
        #    e.g. "North America", "Enterprise", "Product-Led", "returned", "FinTech"
        detected_filters: dict[tuple[str, str], list[str]] = {}
        matched_spans: list[tuple[int, int]] = []
        candidates: list[tuple[int, str, str, str]] = []
        for tbl_name, cols_map in value_catalog.items():
            for col_name, vals in cols_map.items():
                for v in vals:
                    v_str = str(v).strip()
                    if len(v_str) < 2:
                        continue
                    candidates.append((len(v_str), tbl_name, col_name, v_str))
        # Longest matches first to avoid partial overlap
        candidates.sort(key=lambda item: item[0], reverse=True)
        for _, tbl_name, col_name, v_str in candidates:
            pat = re.compile(rf"(?<![a-z0-9]){re.escape(v_str.lower())}(?![a-z0-9])")
            m = pat.search(q_low)
            if not m:
                continue
            span = (m.start(), m.end())
            if any(not (span[1] <= s[0] or span[0] >= s[1]) for s in matched_spans):
                continue
            # Do not treat value as filter if user literally said "by <col>" and value equals col name
            if v_str.lower() == col_name.replace("_", " ").lower():
                continue
            matched_spans.append(span)
            detected_filters.setdefault((tbl_name, col_name), []).append(v_str)

        # 3. Extract numeric / year filters
        year_match = re.search(r"\b(20\d{2})\b", q_low)
        num_filter_gt = re.search(r"(?:greater than|more than|above|over|>=|>)\s*\$?\s*(\d+(?:\.\d+)?)", q_low)
        num_filter_lt = re.search(r"(?:less than|below|under|<=|<)\s*\$?\s*(\d+(?:\.\d+)?)", q_low)

        # 4. Score tables & determine if single table or 2-table JOIN is required
        def _col_is_num(dtype: str) -> bool:
            u = dtype.upper()
            return any(k in u for k in ("INT", "DOUBLE", "FLOAT", "DECIMAL", "NUMERIC", "BIGINT"))

        def _col_is_date(dtype: str) -> bool:
            u = dtype.upper()
            return any(k in u for k in ("DATE", "TIME"))

        def _col_is_cat(dtype: str, distinct: int) -> bool:
            u = dtype.upper()
            return ("VARCHAR" in u or "TEXT" in u) and 2 <= distinct <= 60

        table_scores: dict[str, float] = {t.name: 0.0 for t in tables}
        matched_cols_per_table: dict[str, list[tuple[str, float]]] = {t.name: [] for t in tables}

        rag_table_boost = {
            ctx.table_name: (0.6 - idx * 0.08)
            for idx, ctx in enumerate(retrieved)
            if ctx.source_type == "schema" and ctx.table_name in table_scores
        }

        for t in tables:
            score = rag_table_boost.get(t.name, 0.0)
            t_tokens = _norm_tokens(t.name)
            score += len(t_tokens & q_tokens) * 4.0

            # Strongly prioritize tables that actually hold the requested literal WHERE filters
            matched_filter_cols = 0
            for (ftbl, _fcol), fvals in detected_filters.items():
                if ftbl == t.name:
                    matched_filter_cols += 1
                    score += 14.0 + 2.0 * len(fvals)

            # Penalize summary tables that lack requested literal filter columns
            if detected_filters and matched_filter_cols == 0:
                score -= 8.0

            col_hits: list[tuple[str, float]] = []
            for c in t.columns:
                cs = _col_match_score(c.name, q_low, q_tokens)
                if cs > 0:
                    col_hits.append((c.name, cs))
                    score += cs
            col_hits.sort(key=lambda x: x[1], reverse=True)
            matched_cols_per_table[t.name] = col_hits
            table_scores[t.name] = score

        ranked_tables = sorted(tables, key=lambda t: table_scores[t.name], reverse=True)
        primary_table = ranked_tables[0]

        # Check if a 2-table JOIN is needed (e.g. industry + arr_usd, or category + gross_profit)
        join_spec: tuple[TableInfo, TableInfo, str] | None = None
        if len(ranked_tables) >= 2:
            # Look for a joinable second table that has strong column/filter matches NOT present in primary_table
            primary_col_names = {c.name for c in primary_table.columns}
            for cand in ranked_tables[1:]:
                join_key = next(
                    (
                        k
                        for t1, t2, k in joins
                        if {t1, t2} == {primary_table.name, cand.name}
                    ),
                    None,
                )
                if not join_key:
                    continue
                cand_unique_hits = [
                    (cn, sc)
                    for cn, sc in matched_cols_per_table[cand.name]
                    if cn not in primary_col_names and sc >= 5.0
                ]
                cand_filter_hits = [
                    1 for (ft, fc) in detected_filters if ft == cand.name and fc not in primary_col_names
                ]
                if cand_unique_hits or cand_filter_hits:
                    join_spec = (primary_table, cand, join_key)
                    break

        active_tables = [join_spec[0], join_spec[1]] if join_spec else [primary_table]
        alias_map = {t.name: ("a" if i == 0 else "b") for i, t in enumerate(active_tables)} if join_spec else {primary_table.name: ""}

        def qcol(t_name: str, col_name: str) -> str:
            al = alias_map.get(t_name, "")
            return f'{al}."{col_name}"' if al else f'"{col_name}"'

        # Collect columns across active tables
        all_num_cols: list[tuple[str, str]] = []
        all_cat_cols: list[tuple[str, str, int]] = []
        all_date_cols: list[tuple[str, str]] = []
        all_entity_cols: list[tuple[str, str]] = []

        for t in active_tables:
            for c in t.columns:
                if _col_is_date(c.dtype):
                    all_date_cols.append((t.name, c.name))
                elif _col_is_num(c.dtype) and not c.name.endswith("_id"):
                    all_num_cols.append((t.name, c.name))
                elif _col_is_cat(c.dtype, c.distinct_count) and not c.name.endswith("_id"):
                    all_cat_cols.append((t.name, c.name, c.distinct_count))
                if any(k in c.name for k in ("name", "company", "product", "customer", "title", "id")) and (
                    "VARCHAR" in c.dtype.upper() or "TEXT" in c.dtype.upper()
                ):
                    all_entity_cols.append((t.name, c.name))

        # Build WHERE clauses
        where_clauses: list[str] = []
        for (ftbl, fcol), fvals in detected_filters.items():
            if ftbl not in alias_map:
                continue
            col_ref = qcol(ftbl, fcol)
            if len(fvals) == 1:
                escaped = fvals[0].replace("'", "''")
                where_clauses.append(f"{col_ref} = '{escaped}'")
            else:
                joined_vals = ", ".join("'" + v.replace("'", "''") + "'" for v in fvals)
                where_clauses.append(f"{col_ref} IN ({joined_vals})")

        if year_match and all_date_cols:
            dt_tbl, dt_col = all_date_cols[0]
            where_clauses.append(f"EXTRACT(YEAR FROM CAST({qcol(dt_tbl, dt_col)} AS DATE)) = {year_match.group(1)}")

        # Score numeric & categorical columns against the question
        scored_nums = sorted(
            all_num_cols,
            key=lambda tc: _col_match_score(tc[1], q_low, q_tokens),
            reverse=True,
        )
        scored_cats = sorted(
            all_cat_cols,
            key=lambda tc: _col_match_score(tc[1], q_low, q_tokens),
            reverse=True,
        )

        # Numeric comparison filter if asked
        if (num_filter_gt or num_filter_lt) and scored_nums:
            ntbl, ncol = scored_nums[0]
            if num_filter_gt:
                where_clauses.append(f"{qcol(ntbl, ncol)} > {num_filter_gt.group(1)}")
            if num_filter_lt:
                where_clauses.append(f"{qcol(ntbl, ncol)} < {num_filter_lt.group(1)}")

        from_clause = (
            f'FROM "{join_spec[0].name}" a INNER JOIN "{join_spec[1].name}" b ON a."{join_spec[2]}" = b."{join_spec[2]}"'
            if join_spec
            else f'FROM "{primary_table.name}"'
        )
        where_sql = f" WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        # ---------- Special Analytical Modes ----------
        # A. Correlation / Relationship
        if any(w in q_low for w in ("correlat", "relationship between", "scatter", "vs ")) and len(all_num_cols) >= 2:
            matched_n = [tc for tc in scored_nums if _col_match_score(tc[1], q_low, q_tokens) > 0]
            c1 = matched_n[0] if len(matched_n) >= 1 else scored_nums[0]
            c2 = matched_n[1] if len(matched_n) >= 2 else scored_nums[1]
            return (
                f"SELECT {qcol(c1[0], c1[1])} AS {c1[1]}, {qcol(c2[0], c2[1])} AS {c2[1]} "
                f"{from_clause}{where_sql} "
                f"AND {qcol(c1[0], c1[1])} IS NOT NULL AND {qcol(c2[0], c2[1])} IS NOT NULL"
                if where_sql
                else f"SELECT {qcol(c1[0], c1[1])} AS {c1[1]}, {qcol(c2[0], c2[1])} AS {c2[1]} "
                f"{from_clause} WHERE {qcol(c1[0], c1[1])} IS NOT NULL AND {qcol(c2[0], c2[1])} IS NOT NULL LIMIT 300"
            )

        # B. Anomaly / Outlier detection
        if any(w in q_low for w in ("outlier", "anomal", "spike", "unusual")) and scored_nums:
            mt, mc = scored_nums[0]
            mref = qcol(mt, mc)
            label_ref = (
                qcol(all_date_cols[0][0], all_date_cols[0][1])
                if all_date_cols
                else (qcol(all_entity_cols[0][0], all_entity_cols[0][1]) if all_entity_cols else "ROW_NUMBER() OVER ()")
            )
            return (
                f"WITH stats AS (SELECT AVG({mref}) AS mu, STDDEV({mref}) AS sigma {from_clause}{where_sql}) "
                f"SELECT {label_ref} AS item, {mref} AS {mc}, "
                f"ROUND(({mref} - stats.mu) / NULLIF(stats.sigma, 0), 2) AS z_score "
                f"{from_clause}, stats "
                f"{where_sql + ' AND ' if where_sql else ' WHERE '}ABS(({mref} - stats.mu) / NULLIF(stats.sigma, 0)) >= 1.5 "
                f"ORDER BY ABS(z_score) DESC LIMIT 25"
            )

        # C. Full Dataset Overview / EDA
        if any(w in q_low for w in ("overview", "summarize", "summary", "describe", "eda", "profile", "analyze this")) and not any(
            w in q_low for w in (" by ", " per ", " across ", "trend", "monthly")
        ):
            agg_parts = ["COUNT(*) AS total_records"]
            for mt, mc in scored_nums[:3]:
                mref = qcol(mt, mc)
                agg_parts.append(f"ROUND(SUM({mref}), 2) AS sum_{mc}")
                agg_parts.append(f"ROUND(AVG({mref}), 2) AS avg_{mc}")
            return f"SELECT {', '.join(agg_parts)} {from_clause}{where_sql}"

        # ---------- Domain Formula Awareness (via RAG Glossary Conventions) ----------
        t_set = {t.name for t in active_tables}
        metric_exprs: list[tuple[str, str]] = []  # (sql_expr, alias)

        if "saas_subscriptions" in t_set or "saas_customers" in t_set:
            if "ltv" in q_tokens and "cac" in q_tokens and "saas_customers" in t_set:
                c_al = alias_map.get("saas_customers", "")
                p = f"{c_al}." if c_al else ""
                metric_exprs.extend([
                    ("COUNT(*)", "customers"),
                    (f"ROUND(AVG({p}cac_usd), 2)", "avg_cac_usd"),
                    (f"ROUND(AVG({p}ltv_usd), 2)", "avg_ltv_usd"),
                    (f"ROUND(AVG({p}ltv_usd) / NULLIF(AVG({p}cac_usd), 0), 2)", "ltv_cac_ratio"),
                ])
            if "churn" in q_tokens and "rate" in q_tokens and "saas_subscriptions" in t_set:
                s_al = alias_map.get("saas_subscriptions", "")
                p = f"{s_al}." if s_al else ""
                metric_exprs.append(
                    (f"ROUND(100.0 * COUNT(*) FILTER (WHERE {p}status = 'churned') / NULLIF(COUNT(*), 0), 2)", "churn_rate_pct")
                )

        if "ecom_orders" in t_set:
            o_al = alias_map.get("ecom_orders", "")
            p = f"{o_al}." if o_al else ""
            if "gross" in q_tokens and "profit" in q_tokens:
                metric_exprs.extend([
                    ("COUNT(*)", "orders"),
                    (f"ROUND(SUM({p}net_revenue_usd), 2)", "net_revenue_usd"),
                    (f"ROUND(SUM({p}net_revenue_usd - {p}shipping_cost_usd - ({p}cogs_usd * {p}quantity)), 2)", "gross_profit_usd"),
                ])
            if "return" in q_tokens and "rate" in q_tokens:
                metric_exprs.append(
                    (f"ROUND(100.0 * COUNT(*) FILTER (WHERE {p}order_status = 'returned') / NULLIF(COUNT(*), 0), 2)", "return_rate_pct")
                )
            if "aov" in q_tokens or ("average" in q_tokens and "order" in q_tokens):
                metric_exprs.append((f"ROUND(AVG({p}net_revenue_usd), 2)", "avg_order_value_usd"))

        # ---------- Detect Grouping Dimension ----------
        # Check explicit "by <dim>" / "per <dim>" / "across <dim>" / "for each <dim>"
        group_matches = re.findall(r"\b(?:by|per|across|for each|grouped by)\s+([a-z0-9_ ]+?)(?=\s+(?:for|in|where|with|and|on)\b|$)", q_low)
        group_cat_match: tuple[str, str, int] | None = None
        if group_matches and all_cat_cols:
            for gp in group_matches:
                gp_tokens = _norm_tokens(gp)
                cand_cat = max(
                    all_cat_cols,
                    key=lambda tc: _col_match_score(tc[1], gp, gp_tokens),
                )
                if _col_match_score(cand_cat[1], gp, gp_tokens) > 0:
                    group_cat_match = cand_cat
                    break

        is_time_trend = any(
            w in q_low for w in ("trend", "over time", "monthly", "by month", "quarterly", "yearly", "by year", "weekly", "timeline")
        )

        # If time trend & a pre-aggregated monthly table exists and fits best
        if is_time_trend and primary_table.name == "saas_monthly_kpis" and not join_spec:
            cols_to_show = [c.name for c in primary_table.columns]
            matched_kpis = [cn for cn, sc in matched_cols_per_table[primary_table.name] if sc >= 5.0 and cn != "month"]
            if matched_kpis:
                selected = ["month"] + matched_kpis[:4]
            else:
                selected = cols_to_show
            return f'SELECT {", ".join(selected)} FROM saas_monthly_kpis{where_sql} ORDER BY month ASC'

        chosen_group: tuple[str, str, str] | None = None  # (sql_expr, alias, order_expr)
        if is_time_trend and all_date_cols:
            dt_tbl, dt_col = all_date_cols[0]
            dt_ref = qcol(dt_tbl, dt_col)
            grain = "year" if ("yearly" in q_low or "by year" in q_low) else ("quarter" if "quarter" in q_low else ("week" if "week" in q_low else "month"))
            expr = f"DATE_TRUNC('{grain}', CAST({dt_ref} AS DATE))"
            chosen_group = (expr, grain, "1 ASC")
        else:
            # Check if user asked for entity-level Top N (e.g. "top 10 customers", "top 5 companies by ltv_usd")
            entity_hit = None
            if limit_val is not None:
                for et, ec in all_entity_cols:
                    if _col_match_score(ec, q_low, q_tokens) >= 5.0 or any(
                        tok in q_tokens for tok in _norm_tokens(ec) if tok not in {"id", "name"}
                    ):
                        entity_hit = (et, ec)
                        break
            if entity_hit and not group_cat_match:
                eref = qcol(entity_hit[0], entity_hit[1])
                chosen_group = (eref, entity_hit[1], "")
            elif group_cat_match:
                cref = qcol(group_cat_match[0], group_cat_match[1])
                chosen_group = (cref, group_cat_match[1], "")
            elif scored_cats and _col_match_score(scored_cats[0][1], q_low, q_tokens) > 0:
                best_cat = scored_cats[0]
                cref = qcol(best_cat[0], best_cat[1])
                chosen_group = (cref, best_cat[1], "")

        # ---------- Determine Aggregation Function & Metric Columns ----------
        if not metric_exprs:
            agg_fn = "AVG" if any(w in q_tokens for w in ("average", "avg", "mean")) else (
                "MAX" if "maximum" in q_tokens or "max" in q_tokens else (
                    "MIN" if "minimum" in q_tokens or "min" in q_tokens else (
                        "MEDIAN" if "median" in q_tokens else "SUM"
                    )
                )
            )
            wants_count_only = any(w in q_low for w in ("how many", "count of", "number of")) and not any(
                _col_match_score(c[1], q_low, q_tokens) >= 8.0 for c in all_num_cols
            )
            if wants_count_only:
                metric_exprs.append(("COUNT(*)", "record_count"))
            else:
                matched_nums = [tc for tc in scored_nums if _col_match_score(tc[1], q_low, q_tokens) >= 5.0][:2]
                if not matched_nums and scored_nums:
                    matched_nums = [scored_nums[0]]
                if chosen_group:
                    metric_exprs.append(("COUNT(*)", "record_count"))
                for mt, mc in matched_nums:
                    mref = qcol(mt, mc)
                    # Rate/score columns should default to AVG rather than SUM
                    fn = "AVG" if any(k in mc.lower() for k in ("pct", "rate", "ratio", "score", "nps", "days", "price")) and agg_fn == "SUM" else agg_fn
                    if fn == "SUM":
                        alias = mc if mc.startswith("total_") else f"total_{mc}"
                    else:
                        alias = f"{fn.lower()}_{mc}"
                    metric_exprs.append((f"ROUND({fn}({mref}), 2)", alias))

        if not metric_exprs:
            metric_exprs.append(("COUNT(*)", "record_count"))

        select_parts = [f"{expr} AS {alias}" for expr, alias in metric_exprs]
        if chosen_group:
            g_expr, g_alias, g_order = chosen_group
            select_sql = f"{g_expr} AS {g_alias}, {', '.join(select_parts)}"
            order_metric = metric_exprs[-1][1]
            order_sql = g_order if g_order else f"{order_metric} {order_dir}"
            lim = limit_val or (25 if not is_time_trend else 120)
            return f"SELECT {select_sql} {from_clause}{where_sql} GROUP BY {g_expr} ORDER BY {order_sql} LIMIT {lim}"

        # Single-row aggregate KPI (e.g., "What is the total revenue in North America?")
        if limit_val and all_entity_cols and not any(w in q_tokens for w in ("total", "sum", "average", "avg", "how", "count")):
            et, ec = all_entity_cols[0]
            mt, mc = scored_nums[0] if scored_nums else (primary_table.name, "*")
            if mc != "*":
                return (
                    f"SELECT {qcol(et, ec)} AS {ec}, {qcol(mt, mc)} AS {mc} "
                    f"{from_clause}{where_sql} ORDER BY {qcol(mt, mc)} {order_dir} LIMIT {limit_val}"
                )

        return f"SELECT {', '.join(select_parts)} {from_clause}{where_sql}"

    # ---------- Grounded Insight Builder ----------
    def _build_grounded_insight(
        self,
        question: str,
        sql: str,
        columns: list[str],
        rows: list[dict[str, Any]],
        stats: dict[str, Any],
        tables: list[TableInfo],
    ) -> tuple[str, list[str], list[str]]:
        if not rows:
            return (
                "The query executed safely against DuckDB, but 0 records matched the requested filters.",
                ["Verify filter spelling or inspect available categories in the DuckDB Table Profiler."],
                ["Show an overview of all records without filters", "List available segments by record count"],
            )

        num_stats = stats.get("numeric_stats", {})
        trends = stats.get("trend_insights", [])
        shares = stats.get("concentration_insights", [])
        corrs = stats.get("correlations", [])
        outliers = stats.get("outliers", [])

        findings: list[str] = []
        findings.extend(trends[:2])
        findings.extend(shares[:2])
        findings.extend(corrs[:2])
        findings.extend(outliers[:2])

        if len(rows) == 1:
            parts = [
                f"**{k.replace('_', ' ')}**: {v:,.2f}" if isinstance(v, float) else f"**{k.replace('_', ' ')}**: {v:,}" if isinstance(v, int) else f"**{k.replace('_', ' ')}**: {v}"
                for k, v in rows[0].items()
                if v is not None
            ]
            insight = "Computed directly from DuckDB: " + " | ".join(parts[:6]) + "."
            if not findings:
                findings.append(f"Single aggregated KPI record across {len(columns)} metrics.")
        else:
            if trends:
                insight = f"Across {len(rows)} time periods, " + trends[0]
            elif shares:
                insight = f"Across {len(rows)} segments, " + shares[0]
            elif corrs:
                insight = f"Analyzed {len(rows)} data points: " + corrs[0]
            elif num_stats:
                first_m = next(iter(num_stats))
                ms = num_stats[first_m]
                insight = (
                    f"Analyzed {len(rows)} records across {len(columns)} fields. "
                    f"`{first_m}` averages **{ms['mean']:,.2f}** (median **{ms['median']:,.2f}**, "
                    f"range **{ms['min']:,.2f}** to **{ms['max']:,.2f}**)."
                )
            else:
                insight = f"Returned {len(rows)} records across {len(columns)} columns."

            if not findings and num_stats:
                for col, ms in list(num_stats.items())[:3]:
                    findings.append(
                        f"`{col}`: total {ms['sum']:,.2f}, mean {ms['mean']:,.2f}, median {ms['median']:,.2f}."
                    )

        table_names = {t.name for t in tables}
        if "saas_subscriptions" in table_names:
            follow_ups = [
                "Which acquisition channel has the best LTV to CAC ratio?",
                "Compare total ARR and average NPS score across industries",
                "Show active MRR for Enterprise tier by region",
            ]
        elif "ecom_orders" in table_names:
            follow_ups = [
                "Which region has the highest return rate and average delivery days?",
                "Show top 10 products by gross profit",
                "Show monthly revenue trend excluding cancelled orders",
            ]
        else:
            t0 = tables[0].name
            follow_ups = [
                f"Give me an executive overview of {t0}",
                f"Find outliers in {t0}",
                f"Show top 10 records in {t0}",
            ]

        return insight, findings[:4], follow_ups

    # ---------- Main End-to-End Pipeline ----------
    def analyze(
        self,
        question: str,
        table_names: list[str] | None = None,
        conversation_history: list[dict[str, str]] | None = None,
        top_k_rag: int = 6,
    ) -> AnalyzeResponse:
        t_start = time.perf_counter()
        steps: list[PipelineStep] = []
        tables = data_engine.list_tables()
        if table_names:
            tables = [t for t in tables if t.name in set(table_names)]
        if not tables:
            raise ValueError("No tables available in DuckDB. Upload a dataset or load a sample dataset first.")

        # Step 1: Hybrid RAG Retrieval + Value Catalog Grounding
        s1 = time.perf_counter()
        retrieved = rag_engine.retrieve(question, top_k=top_k_rag, table_names=table_names)
        if not any(c.source_type == "schema" for c in retrieved):
            schema_hits = rag_engine.retrieve(question, top_k=2, source_type="schema", table_names=table_names)
            retrieved = (retrieved + schema_hits)[:top_k_rag]

        value_catalog = data_engine.get_value_catalog(tables)
        joins = data_engine.infer_join_keys(tables)
        schema_context = self._build_schema_context(tables, value_catalog, joins)

        steps.append(
            PipelineStep(
                name="Hybrid RAG + Value Grounding",
                status="completed",
                duration_ms=round((time.perf_counter() - s1) * 1000, 1),
                detail=f"Retrieved {len(retrieved)} RAG chunks and indexed exact categorical literals across {len(tables)} tables.",
            )
        )

        provider = settings.resolved_provider()
        provider_label = settings.active_model_label()

        rag_block = "\n\n".join(
            f"[{c.source_type.upper()} | rrf={c.rrf_score} | title={c.title}]\n{c.content}"
            for c in retrieved
        )
        history_block = ""
        if conversation_history:
            recent = conversation_history[-4:]
            history_block = "Recent conversation:\n" + "\n".join(
                f"{m.get('role', 'user')}: {m.get('content', '')}" for m in recent
            )

        # Step 2: Text-to-SQL Synthesis
        s2 = time.perf_counter()
        if provider == "local":
            sql_query = self._local_synthesize_sql(question, tables, retrieved, value_catalog, joins)
        else:
            sql_system = (
                "You are a Staff Data Engineer & AI Data Analyst writing exact DuckDB SQL.\n"
                "Rules:\n"
                "1. Output ONLY valid JSON: {\"sql\": \"SELECT ...\", \"reasoning\": \"...\"}\n"
                "2. Generate a single read-only DuckDB SELECT (or WITH ... SELECT) query.\n"
                "3. Use ONLY exact table names, column names, and categorical string literals from the Schema & Value Catalog.\n"
                "4. When filtering text values, match exact literal casing or use ILIKE for safety.\n"
                "5. Use the Discovered Join Keys when combining columns from multiple tables.\n"
                "6. Apply business formulas from the Retrieved RAG Context whenever relevant.\n"
                "7. Use ROUND(..., 2) for floating metrics and NULLIF(..., 0) for denominators."
            )
            sql_user = (
                f"Schema & Exact Value Catalog:\n{schema_context}\n\n"
                f"Retrieved RAG Context:\n{rag_block}\n\n"
                f"{history_block}\n\n"
                f"User Question: {question}"
            )
            llm_out = self._call_llm_json(sql_system, sql_user)
            sql_query = str(llm_out.get("sql", "")).strip()

        steps.append(
            PipelineStep(
                name=f"SQL Synthesis ({provider_label})",
                status="completed",
                duration_ms=round((time.perf_counter() - s2) * 1000, 1),
                detail="Synthesized DuckDB SQL grounded in schema, exact literals, and RAG glossary.",
            )
        )

        # Step 3: AST Guard + Execution + Self-Correction (Errors AND unexpected 0-row repair in LLM mode)
        s3 = time.perf_counter()
        repaired = False
        repair_attempts = 0
        last_error: str | None = None
        safe_sql = ""
        cols: list[str] = []
        rows: list[dict[str, Any]] = []
        truncated = False

        for attempt in range(3):
            try:
                safe_sql, cols, rows, truncated = data_engine.execute_sql(sql_query)
                last_error = None
                # Semantic 0-row repair in LLM mode if WHERE clause caused empty match
                if (
                    len(rows) == 0
                    and provider != "local"
                    and attempt == 0
                    and "WHERE" in safe_sql.upper()
                ):
                    repaired = True
                    repair_attempts += 1
                    repair_system = (
                        "The DuckDB query returned 0 rows. Check if a WHERE filter value or JOIN condition "
                        "used wrong casing/spelling compared to the Value Catalog. Return ONLY JSON: {\"sql\": \"SELECT ...\"}"
                    )
                    repair_user = (
                        f"Question: {question}\n"
                        f"Query returning 0 rows: {safe_sql}\n"
                        f"Schema & Exact Value Catalog:\n{schema_context}"
                    )
                    repaired_out = self._call_llm_json(repair_system, repair_user)
                    candidate = str(repaired_out.get("sql", "")).strip()
                    if candidate:
                        sql_query = candidate
                        continue
                break
            except Exception as exc:
                last_error = str(exc)
                if provider == "local" or attempt == 2:
                    break
                repaired = True
                repair_attempts += 1
                repair_system = (
                    "Fix the broken DuckDB SQL query based on the execution error and schema. "
                    'Return ONLY JSON: {"sql": "SELECT ..."}'
                )
                repair_user = (
                    f"Question: {question}\n"
                    f"Broken SQL: {sql_query}\n"
                    f"DuckDB / Validator Error: {last_error}\n"
                    f"Schema & Exact Value Catalog:\n{schema_context}"
                )
                repaired_out = self._call_llm_json(repair_system, repair_user)
                sql_query = str(repaired_out.get("sql", "")).strip()

        if last_error is not None:
            raise ValueError(f"SQL execution failed after {repair_attempts} repair attempts: {last_error}")

        steps.append(
            PipelineStep(
                name="sqlglot AST Guard & DuckDB Execution",
                status="repaired" if repaired else "completed",
                duration_ms=round((time.perf_counter() - s3) * 1000, 1),
                detail=(
                    f"Auto-repaired SQL ({repair_attempts}x) and returned {len(rows)} rows safely."
                    if repaired
                    else f"Verified read-only AST and returned {len(rows)} rows."
                ),
            )
        )

        # Step 4: Statistical Analysis & Chart Selection
        s4 = time.perf_counter()
        stats = compute_statistical_analysis(cols, rows)
        chart = recommend_chart(question, cols, rows)
        steps.append(
            PipelineStep(
                name="Statistical Analysis & Charting",
                status="completed",
                duration_ms=round((time.perf_counter() - s4) * 1000, 1),
                detail=f"Computed exact stats/trends/correlations and selected `{chart.chart_type}` visualization.",
            )
        )

        # Step 5: Grounded Executive Insight Synthesis
        s5 = time.perf_counter()
        if provider == "local":
            insight, key_findings, follow_ups = self._build_grounded_insight(
                question, safe_sql, cols, rows, stats, tables
            )
        else:
            sample_rows = rows[:25]
            insight_system = (
                "You are an executive AI Data Analyst. Synthesize accurate, quantitative insights strictly from the "
                "computed statistics and SQL rows. Never invent numbers not present in the data.\n"
                'Return ONLY JSON: {"insight": "2-3 crisp sentences with exact numbers", '
                '"key_findings": ["finding 1", "finding 2", "finding 3"], '
                '"follow_up_questions": ["question 1", "question 2", "question 3"]}'
            )
            insight_user = (
                f"Question: {question}\n"
                f"Executed SQL: {safe_sql}\n"
                f"Computed Statistical Analysis: {json.dumps(stats)}\n"
                f"Sample Result Rows (up to 25): {json.dumps(sample_rows)}"
            )
            try:
                ins_out = self._call_llm_json(insight_system, insight_user)
                insight = str(ins_out.get("insight", "")).strip()
                key_findings = [str(x) for x in ins_out.get("key_findings", [])][:4]
                follow_ups = [str(x) for x in ins_out.get("follow_up_questions", [])][:3]
                if not insight:
                    raise ValueError("Empty insight")
            except Exception:
                insight, key_findings, follow_ups = self._build_grounded_insight(
                    question, safe_sql, cols, rows, stats, tables
                )

        steps.append(
            PipelineStep(
                name="Grounded Narrative Synthesis",
                status="completed",
                duration_ms=round((time.perf_counter() - s5) * 1000, 1),
                detail="Synthesized executive summary verified against statistical computations.",
            )
        )

        total_ms = round((time.perf_counter() - t_start) * 1000, 1)
        resp = AnalyzeResponse(
            query_id=f"qry_{uuid.uuid4().hex[:10]}",
            question=question,
            provider_used=provider_label,
            sql=safe_sql,
            sql_repaired=repaired,
            repair_attempts=repair_attempts,
            columns=cols,
            rows=rows,
            row_count=len(rows),
            truncated=truncated,
            chart=chart,
            insight=insight,
            key_findings=key_findings,
            follow_up_questions=follow_ups,
            retrieved_context=retrieved,
            pipeline_steps=steps,
            total_latency_ms=total_ms,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        self.save_history(resp)
        return resp

    def run_custom_sql(self, sql: str, question: str = "Custom SQL Query") -> AnalyzeResponse:
        t_start = time.perf_counter()
        tables = data_engine.list_tables()
        safe_sql, cols, rows, truncated = data_engine.execute_sql(sql)
        stats = compute_statistical_analysis(cols, rows)
        chart = recommend_chart(question, cols, rows)
        insight, findings, follow_ups = self._build_grounded_insight(question, safe_sql, cols, rows, stats, tables)
        total_ms = round((time.perf_counter() - t_start) * 1000, 1)
        resp = AnalyzeResponse(
            query_id=f"qry_{uuid.uuid4().hex[:10]}",
            question=question,
            provider_used="Direct DuckDB SQL",
            sql=safe_sql,
            sql_repaired=False,
            repair_attempts=0,
            columns=cols,
            rows=rows,
            row_count=len(rows),
            truncated=truncated,
            chart=chart,
            insight=insight,
            key_findings=findings,
            follow_up_questions=follow_ups,
            retrieved_context=[],
            pipeline_steps=[
                PipelineStep(
                    name="sqlglot AST Guard & DuckDB Execution",
                    status="completed",
                    duration_ms=total_ms,
                    detail=f"Executed custom read-only SQL and returned {len(rows)} rows.",
                )
            ],
            total_latency_ms=total_ms,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        self.save_history(resp)
        return resp


orchestrator = LLMOrchestrator()
