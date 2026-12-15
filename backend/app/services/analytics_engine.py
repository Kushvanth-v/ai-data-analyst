from __future__ import annotations

import math
from typing import Any


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def compute_statistical_analysis(
    columns: list[str],
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute deterministic summary statistics for SQL result rows."""
    numeric_values: dict[str, list[float]] = {}
    for column in columns:
        values = [float(row[column]) for row in rows if column in row and _is_number(row[column])]
        if values:
            numeric_values[column] = values

    numeric_stats: dict[str, dict[str, float | int]] = {}
    for column, values in numeric_values.items():
        ordered = sorted(values)
        count = len(ordered)
        midpoint = count // 2
        median = (
            ordered[midpoint]
            if count % 2
            else (ordered[midpoint - 1] + ordered[midpoint]) / 2.0
        )
        numeric_stats[column] = {
            "count": count,
            "sum": sum(values),
            "mean": sum(values) / count,
            "median": median,
            "min": ordered[0],
            "max": ordered[-1],
        }

    correlations: list[str] = []
    correlation_values: list[dict[str, Any]] = []
    numeric_names = list(numeric_values)
    for index, left in enumerate(numeric_names):
        left_values = numeric_values[left]
        for right in numeric_names[index + 1 :]:
            right_values = numeric_values[right]
            paired = [
                (left_value, right_value)
                for left_value, right_value in zip(left_values, right_values)
                if math.isfinite(left_value) and math.isfinite(right_value)
            ]
            if len(paired) < 2:
                continue

            xs = [pair[0] for pair in paired]
            ys = [pair[1] for pair in paired]
            mean_x = sum(xs) / len(xs)
            mean_y = sum(ys) / len(ys)
            numerator = sum((x - mean_x) * (y - mean_y) for x, y in paired)
            denominator = math.sqrt(
                sum((x - mean_x) ** 2 for x in xs)
                * sum((y - mean_y) ** 2 for y in ys)
            )
            coefficient = numerator / denominator if denominator else 0.0
            coefficient = max(-1.0, min(1.0, coefficient))
            strength = "strong" if abs(coefficient) >= 0.7 else ("moderate" if abs(coefficient) >= 0.4 else "weak")
            direction = "positive" if coefficient >= 0 else "negative"
            correlations.append(
                f"The correlation between `{left}` and `{right}` is {direction} and {strength} (r={coefficient:.3f})."
            )
            correlation_values.append(
                {"left": left, "right": right, "coefficient": round(coefficient, 4)}
            )

    trend_insights: list[str] = []
    ordered_columns = [
        column
        for column in columns
        if any(token in column.lower() for token in ("date", "month", "year", "week", "quarter", "time"))
    ]
    for time_column in ordered_columns:
        for numeric_column in numeric_names:
            values = [row.get(numeric_column) for row in rows if _is_number(row.get(numeric_column))]
            if len(values) >= 2:
                start = float(values[0])
                end = float(values[-1])
                if start != 0:
                    change_pct = ((end - start) / abs(start)) * 100.0
                    trend_insights.append(
                        f"`{numeric_column}` changed from {start:,.2f} to {end:,.2f} "
                        f"({change_pct:+.2f}%) across `{time_column}`."
                    )
                else:
                    trend_insights.append(
                        f"`{numeric_column}` moved from {start:,.2f} to {end:,.2f} across `{time_column}`."
                    )
                break

    concentration_insights: list[str] = []
    concentration_values: list[dict[str, Any]] = []
    for category_column in columns:
        if category_column in numeric_values:
            continue
        for numeric_column in numeric_names:
            grouped: dict[str, float] = {}
            for row in rows:
                label = row.get(category_column)
                value = row.get(numeric_column)
                if label is not None and _is_number(value):
                    key = str(label)
                    grouped[key] = grouped.get(key, 0.0) + float(value)
            if not grouped:
                continue
            total = sum(grouped.values())
            if total == 0:
                continue
            top_label, top_value = max(grouped.items(), key=lambda item: item[1])
            share = top_value / abs(total) * 100.0
            concentration_insights.append(
                f"`{top_label}` is the largest `{category_column}` segment for `{numeric_column}` "
                f"at {share:.2f}% of the result total."
            )
            concentration_values.append(
                {
                    "category": category_column,
                    "metric": numeric_column,
                    "top_label": top_label,
                    "share_pct": round(share, 4),
                }
            )
            break
        if concentration_insights:
            break

    outliers: list[str] = []
    outlier_values: list[dict[str, Any]] = []
    for column, values in numeric_values.items():
        if len(values) < 3:
            continue
        mean = sum(values) / len(values)
        variance = sum((value - mean) ** 2 for value in values) / len(values)
        stddev = math.sqrt(variance)
        if stddev == 0:
            continue
        for index, row in enumerate(rows):
            value = row.get(column)
            if not _is_number(value):
                continue
            z_score = (float(value) - mean) / stddev
            if abs(z_score) >= 2.0:
                outlier_values.append(
                    {"column": column, "row_index": index, "value": float(value), "z_score": round(z_score, 4)}
                )
                outliers.append(
                    f"`{column}` has an outlier value of {float(value):,.2f} (z-score {z_score:.2f})."
                )
        if len(outliers) >= 5:
            break

    return {
        "numeric_stats": numeric_stats,
        "correlations": correlations[:10],
        "correlation_values": correlation_values[:10],
        "trend_insights": trend_insights[:10],
        "concentration_insights": concentration_insights[:10],
        "concentration_values": concentration_values[:10],
        "outliers": outliers[:10],
        "outlier_values": outlier_values[:10],
    }
