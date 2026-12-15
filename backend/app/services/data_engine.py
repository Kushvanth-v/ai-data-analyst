from __future__ import annotations

import io
import math
import re
import sqlite3
import threading
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd
import sqlglot
from sqlglot import exp

from app.config import settings
from app.models.schemas import ColumnProfile, TableInfo, TablePreview

FORBIDDEN_SQL_NODES = tuple(
    node
    for node_name in (
        "Insert",
        "Update",
        "Delete",
        "Drop",
        "Alter",
        "Create",
        "Command",
        "Pragma",
        "Copy",
        "Attach",
        "Detach",
        "Load",
        "Transaction",
        "Commit",
        "Rollback",
        "Set",
        "Use",
        "Grant",
        "Revoke",
        "Merge",
        "TruncateTable",
    )
    if (node := getattr(exp, node_name, None)) is not None
)

FORBIDDEN_FUNCTIONS = {
    "read_csv",
    "read_csv_auto",
    "read_parquet",
    "read_json",
    "read_json_auto",
    "read_text",
    "read_blob",
    "glob",
    "getenv",
    "duckdb_secrets",
    "duckdb_extensions",
    "duckdb_settings",
    "http_get",
    "system",
}

_CURRENCY_NUM_RE = re.compile(r"^[\$\€\£\¥]?\s*-?\d[\d,]*(?:\.\d+)?%?$")


def sanitize_identifier(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", name.strip().lower()).strip("_")
    if not cleaned:
        cleaned = "table"
    if cleaned[0].isdigit():
        cleaned = f"t_{cleaned}"
    return cleaned[:64]


def _serialize_value(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, (float, np.floating)):
        if math.isnan(float(val)) or math.isinf(float(val)):
            return None
        return round(float(val), 4)
    if isinstance(val, (int, np.integer)):
        return int(val)
    if isinstance(val, (bool, np.bool_)):
        return bool(val)
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (pd.Timestamp, datetime, date)):
        return val.isoformat()
    if pd.isna(val):
        return None
    return val


def _clean_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    # Drop completely empty unnamed columns/rows
    df = df.dropna(how="all")
    df = df.loc[:, ~df.columns.astype(str).str.match(r"^Unnamed:\s*\d+$")]

    seen_cols: dict[str, int] = {}
    new_cols: list[str] = []
    for col in df.columns:
        base = sanitize_identifier(str(col))
        if base in seen_cols:
            seen_cols[base] += 1
            base = f"{base}_{seen_cols[base]}"
        else:
            seen_cols[base] = 0
        new_cols.append(base)
    df.columns = new_cols

    for col in df.columns:
        if df[col].dtype == object or pd.api.types.is_string_dtype(df[col]):
            # Strip whitespace cleanly while preserving nulls
            non_null_mask = df[col].notna()
            if not non_null_mask.any():
                continue
            df.loc[non_null_mask, col] = df.loc[non_null_mask, col].astype(str).str.strip()
            df.loc[df[col].isin(["", "nan", "None", "NULL", "N/A", "na", "null"]), col] = None

            sample = df[col].dropna().head(40).astype(str)
            if len(sample) == 0:
                continue

            # 1. Detect currency / percentage / comma-formatted numbers (e.g. "$1,250.50", "14.2%")
            if sample.str.match(_CURRENCY_NUM_RE).mean() >= 0.85:
                cleaned_num = (
                    df[col]
                    .astype(str)
                    .str.replace(r"[\$\€\£\¥,\s%]", "", regex=True)
                )
                parsed_num = pd.to_numeric(cleaned_num, errors="coerce")
                if parsed_num.notna().sum() >= df[col].notna().sum() * 0.85:
                    df[col] = parsed_num
                    continue

            # 2. Detect ISO / common date strings
            if sample.str.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}|^\d{1,2}[-/]\d{1,2}[-/]\d{4}").mean() >= 0.8:
                parsed_dt = pd.to_datetime(df[col], errors="coerce")
                if parsed_dt.notna().sum() >= df[col].notna().sum() * 0.8:
                    df[col] = parsed_dt

    return df


def _read_csv_resilient(content: bytes) -> pd.DataFrame:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = content.decode(enc)
            try:
                df = pd.read_csv(io.StringIO(text))
                if len(df.columns) == 1 and (";" in str(df.columns[0]) or "\t" in str(df.columns[0])):
                    df = pd.read_csv(io.StringIO(text), sep=None, engine="python")
                return df
            except Exception:
                return pd.read_csv(io.StringIO(text), sep=None, engine="python")
        except UnicodeDecodeError:
            continue
    return pd.read_csv(io.BytesIO(content), encoding="latin-1", on_bad_lines="skip")


class DataEngine:
    """Thread-safe DuckDB analytical engine with schema profiling, value catalog, and AST-guarded SQL execution."""

    def __init__(self, db_path: Path | None = None, meta_path: Path | None = None) -> None:
        self.db_path = db_path or (settings.data_dir / "analyst.duckdb")
        self.meta_path = meta_path or (settings.data_dir / "metadata.db")
        self._lock = threading.RLock()
        self._init_meta_db()

    def _get_duck(self) -> duckdb.DuckDBPyConnection:
        return duckdb.connect(str(self.db_path))

    def _init_meta_db(self) -> None:
        with sqlite3.connect(self.meta_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS table_registry (
                    name TEXT PRIMARY KEY,
                    dataset_group TEXT NOT NULL,
                    description TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def register_table_meta(self, name: str, dataset_group: str, description: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with sqlite3.connect(self.meta_path) as conn:
            conn.execute(
                """
                INSERT INTO table_registry (name, dataset_group, description, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    dataset_group=excluded.dataset_group,
                    description=excluded.description
                """,
                (name, dataset_group, description, now),
            )
            conn.commit()

    def get_table_meta(self, name: str) -> dict[str, str]:
        with sqlite3.connect(self.meta_path) as conn:
            row = conn.execute(
                "SELECT dataset_group, description, created_at FROM table_registry WHERE name = ?",
                (name,),
            ).fetchone()
        if row:
            return {"dataset_group": row[0], "description": row[1], "created_at": row[2]}
        return {
            "dataset_group": "custom",
            "description": "",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

    def ingest_dataframe(
        self,
        df: pd.DataFrame,
        table_name: str,
        dataset_group: str = "custom",
        description: str = "",
    ) -> TableInfo:
        safe_name = sanitize_identifier(table_name)
        df = _clean_dataframe(df)

        with self._lock:
            con = self._get_duck()
            try:
                con.register("_incoming_df", df)
                con.execute(f'CREATE OR REPLACE TABLE "{safe_name}" AS SELECT * FROM _incoming_df')
                con.unregister("_incoming_df")
            finally:
                con.close()

        self.register_table_meta(safe_name, dataset_group, description)
        return self.profile_table(safe_name)

    def ingest_file(
        self,
        filename: str,
        content: bytes,
        dataset_group: str = "uploaded",
        description: str = "",
    ) -> list[TableInfo]:
        ext = Path(filename).suffix.lower()
        stem = sanitize_identifier(Path(filename).stem)
        tables: list[TableInfo] = []

        if ext == ".csv":
            df = _read_csv_resilient(content)
            tables.append(self.ingest_dataframe(df, stem, dataset_group, description or f"Uploaded CSV: {filename}"))
        elif ext in {".xlsx", ".xls"}:
            xl = pd.ExcelFile(io.BytesIO(content))
            for sheet in xl.sheet_names:
                df = xl.parse(sheet)
                if df.empty:
                    continue
                tname = stem if len(xl.sheet_names) == 1 else f"{stem}_{sanitize_identifier(sheet)}"
                tables.append(
                    self.ingest_dataframe(
                        df,
                        tname,
                        dataset_group,
                        description or f"Uploaded Excel sheet '{sheet}' from {filename}",
                    )
                )
        elif ext == ".json":
            df = pd.read_json(io.BytesIO(content))
            tables.append(self.ingest_dataframe(df, stem, dataset_group, description or f"Uploaded JSON: {filename}"))
        else:
            raise ValueError(f"Unsupported file format '{ext}'. Please upload CSV, Excel (.xlsx), or JSON.")

        return tables

    def list_tables(self) -> list[TableInfo]:
        with self._lock:
            con = self._get_duck()
            try:
                rows = con.execute(
                    "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main' ORDER BY table_name"
                ).fetchall()
            finally:
                con.close()

        result: list[TableInfo] = []
        for (table_name,) in rows:
            if table_name.startswith("_"):
                continue
            result.append(self.profile_table(table_name))
        return result

    def profile_table(self, table_name: str) -> TableInfo:
        safe_name = sanitize_identifier(table_name)
        meta = self.get_table_meta(safe_name)

        with self._lock:
            con = self._get_duck()
            try:
                row_count = int(con.execute(f'SELECT COUNT(*) FROM "{safe_name}"').fetchone()[0])
                col_rows = con.execute(f'DESCRIBE "{safe_name}"').fetchall()
                profiles: list[ColumnProfile] = []

                for col_name, col_type, null_flag, *_ in col_rows:
                    stats_q = f'''
                        SELECT
                            COUNT(*) - COUNT("{col_name}") AS null_cnt,
                            COUNT(DISTINCT "{col_name}") AS distinct_cnt
                        FROM "{safe_name}"
                    '''
                    null_cnt, distinct_cnt = con.execute(stats_q).fetchone()
                    null_cnt = int(null_cnt or 0)
                    distinct_cnt = int(distinct_cnt or 0)
                    null_pct = round((null_cnt / row_count) * 100, 2) if row_count else 0.0

                    min_val = max_val = mean_val = None
                    upper_type = str(col_type).upper()
                    is_numeric = any(
                        tok in upper_type
                        for tok in ("INT", "DOUBLE", "FLOAT", "DECIMAL", "NUMERIC", "BIGINT", "HUGEINT")
                    )
                    is_temporal = any(tok in upper_type for tok in ("DATE", "TIME", "TIMESTAMP"))

                    if row_count > 0 and (is_numeric or is_temporal):
                        if is_numeric:
                            agg = con.execute(
                                f'SELECT MIN("{col_name}"), MAX("{col_name}"), AVG("{col_name}") FROM "{safe_name}"'
                            ).fetchone()
                            min_val = _serialize_value(agg[0])
                            max_val = _serialize_value(agg[1])
                            mean_val = _serialize_value(agg[2])
                        else:
                            agg = con.execute(
                                f'SELECT MIN("{col_name}"), MAX("{col_name}") FROM "{safe_name}"'
                            ).fetchone()
                            min_val = _serialize_value(agg[0])
                            max_val = _serialize_value(agg[1])

                    sample_limit = 15 if distinct_cnt <= 30 else 6
                    sample_rows = con.execute(
                        f'''
                        SELECT DISTINCT "{col_name}"
                        FROM "{safe_name}"
                        WHERE "{col_name}" IS NOT NULL
                        ORDER BY 1
                        LIMIT {sample_limit}
                        '''
                    ).fetchall()
                    samples = [_serialize_value(r[0]) for r in sample_rows]

                    profiles.append(
                        ColumnProfile(
                            name=col_name,
                            dtype=str(col_type),
                            nullable=(str(null_flag).upper() == "YES"),
                            null_count=null_cnt,
                            null_pct=null_pct,
                            distinct_count=distinct_cnt,
                            min_value=min_val,
                            max_value=max_val,
                            mean_value=mean_val,
                            sample_values=samples,
                        )
                    )
            finally:
                con.close()

        return TableInfo(
            name=safe_name,
            dataset_group=meta["dataset_group"],
            description=meta["description"],
            row_count=row_count,
            column_count=len(profiles),
            columns=profiles,
            created_at=meta["created_at"],
        )

    def get_value_catalog(self, tables: list[TableInfo]) -> dict[str, dict[str, list[str]]]:
        """Return exact distinct string values for categorical columns (distinct <= 50) across tables."""
        catalog: dict[str, dict[str, list[str]]] = {}
        with self._lock:
            con = self._get_duck()
            try:
                for tbl in tables:
                    tbl_vals: dict[str, list[str]] = {}
                    for col in tbl.columns:
                        if (
                            ("VARCHAR" in col.dtype.upper() or "TEXT" in col.dtype.upper())
                            and 1 <= col.distinct_count <= 50
                            and not col.name.endswith("_id")
                        ):
                            rows = con.execute(
                                f'SELECT DISTINCT CAST("{col.name}" AS VARCHAR) FROM "{tbl.name}" '
                                f'WHERE "{col.name}" IS NOT NULL ORDER BY 1 LIMIT 50'
                            ).fetchall()
                            vals = [str(r[0]) for r in rows if r[0] is not None]
                            if vals:
                                tbl_vals[col.name] = vals
                    catalog[tbl.name] = tbl_vals
            finally:
                con.close()
        return catalog

    def infer_join_keys(self, tables: list[TableInfo]) -> list[tuple[str, str, str]]:
        """Discover likely JOIN relationships between tables by matching *_id or identical key columns."""
        joins: list[tuple[str, str, str]] = []
        for i in range(len(tables)):
            t1 = tables[i]
            cols1 = {c.name: c for c in t1.columns}
            for j in range(i + 1, len(tables)):
                t2 = tables[j]
                cols2 = {c.name: c for c in t2.columns}
                shared = set(cols1.keys()) & set(cols2.keys())
                # Prioritize *_id keys first
                id_keys = sorted(k for k in shared if k.endswith("_id") or k == "id")
                for key in id_keys:
                    joins.append((t1.name, t2.name, key))
        return joins

    def preview_table(self, table_name: str, limit: int = 50) -> TablePreview:
        safe_name = sanitize_identifier(table_name)
        limit = max(1, min(limit, 200))
        with self._lock:
            con = self._get_duck()
            try:
                total = int(con.execute(f'SELECT COUNT(*) FROM "{safe_name}"').fetchone()[0])
                rel = con.execute(f'SELECT * FROM "{safe_name}" LIMIT {limit}')
                cols = [d[0] for d in rel.description]
                raw_rows = rel.fetchall()
            finally:
                con.close()

        rows = [{col: _serialize_value(val) for col, val in zip(cols, row)} for row in raw_rows]
        return TablePreview(table_name=safe_name, columns=cols, rows=rows, total_rows=total)

    def delete_table(self, table_name: str) -> None:
        safe_name = sanitize_identifier(table_name)
        with self._lock:
            con = self._get_duck()
            try:
                con.execute(f'DROP TABLE IF EXISTS "{safe_name}"')
            finally:
                con.close()
        with sqlite3.connect(self.meta_path) as conn:
            conn.execute("DELETE FROM table_registry WHERE name = ?", (safe_name,))
            conn.commit()

    def clear_dataset_group(self, dataset_group: str) -> list[str]:
        with sqlite3.connect(self.meta_path) as conn:
            names = [
                r[0]
                for r in conn.execute(
                    "SELECT name FROM table_registry WHERE dataset_group = ?", (dataset_group,)
                ).fetchall()
            ]
        for name in names:
            self.delete_table(name)
        return names

    def validate_read_only_sql(self, sql: str, max_rows: int | None = None) -> str:
        """Strictly parse SQL via sqlglot AST to enforce read-only analytical queries."""
        cleaned = sql.strip()
        cleaned = re.sub(r"^```(?:sql)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned).strip()
        cleaned = cleaned.rstrip(";").strip()
        if not cleaned:
            raise ValueError("Generated SQL is empty.")

        try:
            statements = sqlglot.parse(cleaned, read="duckdb")
        except Exception as exc:
            raise ValueError(f"SQL syntax error: {exc}") from exc

        if len(statements) != 1 or statements[0] is None:
            raise ValueError("Only a single read-only SELECT statement is permitted.")

        ast = statements[0]
        if not isinstance(ast, (exp.Select, exp.Union, exp.Subquery)):
            raise ValueError(
                f"Blocked non-SELECT SQL statement ({type(ast).__name__}). Only analytical SELECT queries are allowed."
            )

        for node in ast.walk():
            if FORBIDDEN_SQL_NODES and isinstance(node, FORBIDDEN_SQL_NODES):
                raise ValueError(f"Blocked unsafe SQL operation: {type(node).__name__}")
            if isinstance(node, exp.Anonymous):
                fn_name = (node.name or "").lower()
                if fn_name in FORBIDDEN_FUNCTIONS:
                    raise ValueError(f"Blocked restricted function: {fn_name}")
            if isinstance(node, exp.Func):
                fn_name = node.sql_name().lower() if hasattr(node, "sql_name") else ""
                if fn_name in FORBIDDEN_FUNCTIONS:
                    raise ValueError(f"Blocked restricted function: {fn_name}")

        cap = max_rows or settings.max_sql_rows
        if isinstance(ast, exp.Select) and ast.args.get("limit") is None:
            ast = ast.limit(cap)
            return ast.sql(dialect="duckdb")
        return ast.sql(dialect="duckdb")

    def execute_sql(self, sql: str, max_rows: int | None = None) -> tuple[str, list[str], list[dict[str, Any]], bool]:
        safe_sql = self.validate_read_only_sql(sql, max_rows=max_rows)
        cap = max_rows or settings.max_sql_rows

        with self._lock:
            con = self._get_duck()
            try:
                rel = con.execute(safe_sql)
                cols = [d[0] for d in rel.description] if rel.description else []
                fetched = rel.fetchmany(cap + 1)
            finally:
                con.close()

        truncated = len(fetched) > cap
        if truncated:
            fetched = fetched[:cap]

        rows = [{col: _serialize_value(val) for col, val in zip(cols, row)} for row in fetched]
        return safe_sql, cols, rows, truncated


data_engine = DataEngine()
