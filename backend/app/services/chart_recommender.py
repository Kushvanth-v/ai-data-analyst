from __future__ import annotations

from typing import Any

from app.models.schemas import ChartConfig, ChartSeries

PALETTE = ["#6366f1", "#06b6d4", "#10b981", "#f59e0b", "#ec4899", "#8b5cf6"]


def _is_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _infer_value_format(col_names: list[str]) -> str:
    joined = " ".join(col_names).lower()
    if any(k in joined for k in ("usd", "mrr", "arr", "revenue", "price", "ltv", "cac", "profit", "cost", "aov")):
        return "currency"
    if any(k in joined for k in ("pct", "rate", "percent", "ratio", "margin")):
        return "percent"
    return "number"


def recommend_chart(
    question: str,
    columns: list[str],
    rows: list[dict[str, Any]],
) -> ChartConfig:
    """Heuristically pick the clearest visualization and axis mappings from query output."""
    if not rows or not columns:
        return ChartConfig(chart_type="table", title=question[:72], y_keys=[])

    numeric_cols: list[str] = []
    temporal_cols: list[str] = []
    categorical_cols: list[str] = []

    for col in columns:
        non_null = [r[col] for r in rows if r.get(col) is not None]
        if not non_null:
            categorical_cols.append(col)
            continue
        sample = non_null[0]
        col_low = col.lower()
        if any(t in col_low for t in ("month", "date", "period", "week", "year", "day", "quarter")) and isinstance(sample, str):
            temporal_cols.append(col)
        elif all(_is_number(v) for v in non_null[:20]):
            numeric_cols.append(col)
        else:
            categorical_cols.append(col)

    val_format = _infer_value_format(numeric_cols)

    # Single-row summary -> KPI cards
    if len(rows) == 1 and numeric_cols:
        cards = []
        for col in columns[:6]:
            cards.append(
                {
                    "label": col.replace("_", " ").title(),
                    "value": rows[0].get(col),
                    "format": _infer_value_format([col]) if col in numeric_cols else "text",
                }
            )
        return ChartConfig(
            chart_type="kpi",
            title=question[:80],
            value_format=val_format,  # type: ignore[arg-type]
            kpi_cards=cards,
        )

    # Time series -> Area or Line
    if temporal_cols and numeric_cols:
        x_col = temporal_cols[0]
        series = [
            ChartSeries(
                key=col,
                label=col.replace("_", " ").title(),
                color=PALETTE[idx % len(PALETTE)],
            )
            for idx, col in enumerate(numeric_cols[:4])
        ]
        q_low = question.lower()
        chart_type = "area" if len(series) == 1 and any(w in q_low for w in ("trend", "growth", "over time", "mrr", "revenue")) else "line"
        return ChartConfig(
            chart_type=chart_type,  # type: ignore[arg-type]
            title=question[:80],
            x_key=x_col,
            y_keys=series,
            value_format=val_format,  # type: ignore[arg-type]
        )

    # Categorical + Numeric
    if categorical_cols and numeric_cols:
        x_col = categorical_cols[0]
        series = [
            ChartSeries(
                key=col,
                label=col.replace("_", " ").title(),
                color=PALETTE[idx % len(PALETTE)],
            )
            for idx, col in enumerate(numeric_cols[:4])
        ]
        q_low = question.lower()
        if len(rows) <= 6 and len(series) == 1 and any(w in q_low for w in ("share", "distribution", "breakdown", "mix", "proportion")):
            chart_type = "pie"
        elif len(series) > 1:
            chart_type = "grouped_bar"
        else:
            chart_type = "bar"
        return ChartConfig(
            chart_type=chart_type,  # type: ignore[arg-type]
            title=question[:80],
            x_key=x_col,
            y_keys=series,
            value_format=val_format,  # type: ignore[arg-type]
        )

    # Two numeric columns without categories -> Scatter
    if len(numeric_cols) >= 2 and len(rows) >= 5:
        return ChartConfig(
            chart_type="scatter",
            title=question[:80],
            x_key=numeric_cols[0],
            y_keys=[
                ChartSeries(
                    key=numeric_cols[1],
                    label=numeric_cols[1].replace("_", " ").title(),
                    color=PALETTE[0],
                )
            ],
            value_format=val_format,  # type: ignore[arg-type]
        )

    return ChartConfig(chart_type="table", title=question[:80], y_keys=[])
