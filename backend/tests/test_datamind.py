from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402
from app.services.data_engine import DataEngine  # noqa: E402
from app.services.rag_engine import HybridRAGEngine  # noqa: E402
from app.services.analytics_engine import compute_statistical_analysis  # noqa: E402


@pytest.fixture()
def isolated_engines(tmp_path: Path):
    de = DataEngine(
        db_path=tmp_path / "test.duckdb",
        meta_path=tmp_path / "meta.db",
    )
    re = HybridRAGEngine(db_path=tmp_path / "rag.db")
    return de, re


def test_analytics_engine_computes_numeric_stats_and_correlation():
    rows = [
        {"month": "2026-01", "revenue": 100.0, "cost": 80.0},
        {"month": "2026-02", "revenue": 200.0, "cost": 130.0},
        {"month": "2026-03", "revenue": 300.0, "cost": 190.0},
    ]
    stats = compute_statistical_analysis(["month", "revenue", "cost"], rows)

    assert stats["numeric_stats"]["revenue"]["mean"] == 200.0
    assert stats["numeric_stats"]["revenue"]["median"] == 200.0
    assert stats["correlations"]
    assert "correlation" in stats["correlations"][0].lower()


def test_sql_ast_guard_blocks_mutations_and_unsafe_functions(isolated_engines):
    de, _ = isolated_engines
    df = pd.DataFrame({"region": ["US", "EU"], "revenue": [100.0, 250.0]})
    de.ingest_dataframe(df, "sales_test", dataset_group="test")

    safe_sql = de.validate_read_only_sql("SELECT region, SUM(revenue) AS rev FROM sales_test GROUP BY region")
    assert "SELECT" in safe_sql.upper()
    assert "LIMIT" in safe_sql.upper()

    for bad_sql in [
        "DROP TABLE sales_test",
        "DELETE FROM sales_test WHERE region = 'US'",
        "INSERT INTO sales_test VALUES ('APAC', 50)",
        "SELECT * FROM sales_test; DROP TABLE sales_test",
        "SELECT * FROM read_csv_auto('/etc/passwd')",
        "COPY sales_test TO 'out.csv'",
    ]:
        with pytest.raises(ValueError):
            de.validate_read_only_sql(bad_sql)


def test_messy_csv_currency_percentage_and_date_cleaning(isolated_engines):
    de, _ = isolated_engines
    csv_bytes = (
        b"Order Date,Category,Sales Amount,Discount Pct\n"
        b"2026-01-15, Electronics ,\"$1,250.50\",10.5%\n"
        b"2026-02-20, Furniture ,\"$840.00\",5.0%\n"
    )
    tables = de.ingest_file("messy_sales.csv", csv_bytes)
    assert len(tables) == 1
    t = tables[0]
    col_types = {c.name: c.dtype.upper() for c in t.columns}
    assert "DOUBLE" in col_types["sales_amount"] or "FLOAT" in col_types["sales_amount"]
    assert "DOUBLE" in col_types["discount_pct"] or "FLOAT" in col_types["discount_pct"]
    assert "TIMESTAMP" in col_types["order_date"] or "DATE" in col_types["order_date"]
    _, _, rows, _ = de.execute_sql("SELECT ROUND(SUM(sales_amount), 2) AS total_sales FROM messy_sales")
    assert rows[0]["total_sales"] == 2090.5


def test_hybrid_rag_retrieves_schema_and_glossary(isolated_engines):
    de, re = isolated_engines
    df = pd.DataFrame(
        {
            "customer_id": ["C1", "C2", "C3"],
            "mrr_usd": [500.0, 1200.0, 300.0],
            "status": ["active", "active", "churned"],
        }
    )
    tbl = de.ingest_dataframe(df, "subscriptions", dataset_group="test")
    re.index_table_schema(tbl)
    re.add_glossary_document(
        title="ARR Formula",
        content="Annual Recurring Revenue (ARR) is calculated as SUM(mrr_usd) * 12 for active subscriptions.",
    )
    re.add_few_shot_example(
        question="What is total active ARR?",
        sql="SELECT ROUND(SUM(mrr_usd) * 12, 2) AS arr_usd FROM subscriptions WHERE status = 'active'",
        table_name="subscriptions",
    )

    hits = re.retrieve("How do I calculate Annual Recurring Revenue ARR?", top_k=3)
    assert len(hits) == 3
    source_types = {h.source_type for h in hits}
    assert "glossary" in source_types
    assert hits[0].rrf_score > 0


def test_accuracy_across_joins_filters_top_n_correlations_and_custom_csv():
    with TestClient(app) as client:
        # Ensure SaaS sample is active
        client.post("/api/datasets/sample/saas?replace_existing=true")

        # 1. Multi-table JOIN + WHERE filter + GROUP BY
        r1 = client.post(
            "/api/analyze/query",
            json={"question": "Compare active ARR and NPS score across industries"},
        )
        assert r1.status_code == 200
        d1 = r1.json()
        assert "JOIN" in d1["sql"].upper()
        assert "industry" in [c.lower() for c in d1["columns"]]
        assert d1["row_count"] >= 3

        # 2. Exact literal filter extraction (Enterprise + North America + active)
        r2 = client.post(
            "/api/analyze/query",
            json={"question": "What is total active mrr_usd for Enterprise in North America?"},
        )
        assert r2.status_code == 200
        d2 = r2.json()
        assert "Enterprise" in d2["sql"]
        assert "North America" in d2["sql"]
        assert d2["row_count"] == 1

        # 3. Top N entity ranking
        r3 = client.post(
            "/api/analyze/query",
            json={"question": "Show top 5 companies by ltv_usd"},
        )
        assert r3.status_code == 200
        d3 = r3.json()
        assert d3["row_count"] == 5

        # 4. Correlation analysis
        r4 = client.post(
            "/api/analyze/query",
            json={"question": "Show correlation between cac_usd and ltv_usd"},
        )
        assert r4.status_code == 200
        d4 = r4.json()
        assert d4["row_count"] >= 50
        assert "correlation" in d4["insight"].lower() or any("correlation" in f.lower() for f in d4["key_findings"])

        # 5. Upload arbitrary custom CSV and ask filtered + grouped query
        custom_csv = (
            b"month,region,category,revenue,units\n"
            b"2026-01-01,West,Cloud,12000,10\n"
            b"2026-01-01,East,Cloud,18000,15\n"
            b"2026-02-01,West,Hardware,9500,8\n"
            b"2026-02-01,East,Cloud,22000,18\n"
        )
        up = client.post(
            "/api/datasets/upload",
            files={"file": ("regional_sales.csv", custom_csv, "text/csv")},
        )
        assert up.status_code == 200

        r5 = client.post(
            "/api/analyze/query",
            json={
                "question": "What is total revenue by region for Cloud?",
                "table_names": ["regional_sales"],
            },
        )
        assert r5.status_code == 200
        d5 = r5.json()
        assert "Cloud" in d5["sql"]
        assert d5["row_count"] == 2
        totals = {row["region"]: row["total_revenue"] for row in d5["rows"]}
        assert totals["East"] == 40000.0
        assert totals["West"] == 12000.0

        # Cleanup custom table and restore SaaS sample cleanly
        client.delete("/api/datasets/tables/regional_sales")
        client.post("/api/datasets/sample/saas?replace_existing=true")
