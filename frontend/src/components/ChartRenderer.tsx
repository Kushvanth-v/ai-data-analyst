import { useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { BarChart3, LineChart as LineIcon, PieChart as PieIcon, Table2, TrendingUp } from "lucide-react";
import type { ChartConfig } from "../types";

const COLORS = ["#6366f1", "#06b6d4", "#10b981", "#f59e0b", "#ec4899", "#8b5cf6"];

function formatValue(val: unknown, format: string): string {
  if (val === null || val === undefined) return "—";
  if (typeof val !== "number") return String(val);
  if (format === "currency") {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: "USD",
      maximumFractionDigits: Math.abs(val) >= 100 ? 0 : 2,
    }).format(val);
  }
  if (format === "percent") {
    return `${val.toFixed(2)}%`;
  }
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(val);
}

function compactAxis(val: unknown, format: string): string {
  if (typeof val !== "number") {
    const s = String(val ?? "");
    // Trim ISO timestamps like 2026-01-01T00:00:00 -> 2026-01-01
    return /^\d{4}-\d{2}-\d{2}T/.test(s) ? s.slice(0, 10) : s;
  }
  if (format === "percent") return `${val}%`;
  const prefix = format === "currency" ? "$" : "";
  if (Math.abs(val) >= 1_000_000) return `${prefix}${(val / 1_000_000).toFixed(1)}M`;
  if (Math.abs(val) >= 1_000) return `${prefix}${(val / 1_000).toFixed(1)}K`;
  return `${prefix}${val}`;
}

function getSeriesScales(rows: Record<string, unknown>[], keys: string[]): { needsDualAxis: boolean; secondaryKeys: Set<string> } {
  if (keys.length < 2 || rows.length === 0) return { needsDualAxis: false, secondaryKeys: new Set() };
  const maxes = keys.map((k) => {
    const vals = rows.map((r) => (typeof r[k] === "number" ? Math.abs(r[k] as number) : 0));
    return Math.max(0.0001, ...vals);
  });
  const primaryMax = maxes[0];
  const secondary = new Set<string>();
  keys.forEach((k, idx) => {
    if (idx > 0 && (primaryMax / maxes[idx] > 15 || maxes[idx] / primaryMax > 15)) {
      secondary.add(k);
    }
  });
  return { needsDualAxis: secondary.size > 0, secondaryKeys: secondary };
}

interface Props {
  chart: ChartConfig;
  columns: string[];
  rows: Record<string, unknown>[];
}

export function ChartRenderer({ chart, columns, rows }: Props) {
  const [overrideType, setOverrideType] = useState<string>("auto");
  const activeType = overrideType === "auto" ? chart.chart_type : overrideType;

  const canChart = Boolean(chart.x_key && chart.y_keys.length > 0 && rows.length > 0);
  const firstSeries = chart.y_keys[0];
  const { needsDualAxis, secondaryKeys } = getSeriesScales(
    rows,
    chart.y_keys.map((s) => s.key)
  );

  const renderChartBody = () => {
    if (rows.length === 0) {
      return (
        <div className="flex h-64 items-center justify-center text-sm text-slate-400">
          Query returned 0 rows.
        </div>
      );
    }

    if (activeType === "kpi" && chart.kpi_cards.length > 0) {
      return (
        <div className="grid grid-cols-1 gap-4 py-2 sm:grid-cols-2 lg:grid-cols-3">
          {chart.kpi_cards.map((card, i) => (
            <div
              key={i}
              className="rounded-xl border border-slate-800 bg-slate-900/80 p-5 shadow-inner"
            >
              <div className="text-xs font-medium uppercase tracking-wider text-slate-400">
                {card.label}
              </div>
              <div className="mt-2 text-2xl font-bold tracking-tight text-white">
                {formatValue(card.value, card.format)}
              </div>
            </div>
          ))}
        </div>
      );
    }

    if (activeType === "table" || !canChart) {
      return (
        <div className="max-h-96 overflow-auto rounded-lg border border-slate-800">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-slate-900/95 text-slate-300 backdrop-blur">
              <tr>
                {columns.map((col) => (
                  <th key={col} className="border-b border-slate-800 px-3 py-2.5 font-semibold">
                    {col}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {rows.slice(0, 100).map((row, idx) => (
                <tr key={idx} className="hover:bg-slate-800/40">
                  {columns.map((col) => (
                    <td key={col} className="whitespace-nowrap px-3 py-2 text-slate-300">
                      {row[col] === null || row[col] === undefined ? (
                        <span className="text-slate-600">null</span>
                      ) : (
                        String(row[col])
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }

    if (activeType === "pie" && firstSeries && chart.x_key) {
      return (
        <div className="h-80 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={rows.slice(0, 12)}
                dataKey={firstSeries.key}
                nameKey={chart.x_key}
                cx="50%"
                cy="50%"
                innerRadius={62}
                outerRadius={112}
                paddingAngle={3}
              >
                {rows.slice(0, 12).map((_, idx) => (
                  <Cell key={idx} fill={COLORS[idx % COLORS.length]} />
                ))}
              </Pie>
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  border: "1px solid #334155",
                  borderRadius: "10px",
                  color: "#f8fafc",
                }}
                formatter={(v: unknown) => formatValue(v, chart.value_format)}
              />
              <Legend />
            </PieChart>
          </ResponsiveContainer>
        </div>
      );
    }

    if (activeType === "line" && chart.x_key) {
      return (
        <div className="h-80 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={rows} margin={{ top: 10, right: 20, left: 6, bottom: 10 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis
                dataKey={chart.x_key}
                stroke="#64748b"
                tick={{ fontSize: 11 }}
                tickFormatter={(v) => compactAxis(v, "text")}
              />
              <YAxis
                yAxisId="left"
                stroke="#64748b"
                tick={{ fontSize: 11 }}
                tickFormatter={(v) => compactAxis(v, chart.value_format)}
              />
              {needsDualAxis && (
                <YAxis
                  yAxisId="right"
                  orientation="right"
                  stroke="#64748b"
                  tick={{ fontSize: 11 }}
                  tickFormatter={(v) => compactAxis(v, "number")}
                />
              )}
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  border: "1px solid #334155",
                  borderRadius: "10px",
                  color: "#f8fafc",
                }}
                formatter={(v: unknown) => formatValue(v, chart.value_format)}
              />
              <Legend />
              {chart.y_keys.map((s, idx) => (
                <Line
                  key={s.key}
                  yAxisId={secondaryKeys.has(s.key) ? "right" : "left"}
                  type="monotone"
                  dataKey={s.key}
                  name={s.label}
                  stroke={s.color || COLORS[idx % COLORS.length]}
                  strokeWidth={2.5}
                  dot={{ r: 3 }}
                  activeDot={{ r: 5 }}
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      );
    }

    if (activeType === "area" && chart.x_key) {
      return (
        <div className="h-80 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={rows} margin={{ top: 10, right: 20, left: 6, bottom: 10 }}>
              <defs>
                {chart.y_keys.map((s, idx) => {
                  const color = s.color || COLORS[idx % COLORS.length];
                  return (
                    <linearGradient key={s.key} id={`grad-${idx}`} x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor={color} stopOpacity={0.42} />
                      <stop offset="95%" stopColor={color} stopOpacity={0.02} />
                    </linearGradient>
                  );
                })}
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey={chart.x_key} stroke="#64748b" tick={{ fontSize: 11 }} />
              <YAxis
                stroke="#64748b"
                tick={{ fontSize: 11 }}
                tickFormatter={(v) => compactAxis(v, chart.value_format)}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  border: "1px solid #334155",
                  borderRadius: "10px",
                  color: "#f8fafc",
                }}
                formatter={(v: unknown) => formatValue(v, chart.value_format)}
              />
              <Legend />
              {chart.y_keys.map((s, idx) => {
                const color = s.color || COLORS[idx % COLORS.length];
                return (
                  <Area
                    key={s.key}
                    type="monotone"
                    dataKey={s.key}
                    name={s.label}
                    stroke={color}
                    fill={`url(#grad-${idx})`}
                    strokeWidth={2.5}
                  />
                );
              })}
            </AreaChart>
          </ResponsiveContainer>
        </div>
      );
    }

    if (activeType === "scatter" && chart.x_key && firstSeries) {
      return (
        <div className="h-80 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <ScatterChart margin={{ top: 10, right: 20, left: 6, bottom: 10 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey={chart.x_key} name={chart.x_key} stroke="#64748b" tick={{ fontSize: 11 }} />
              <YAxis dataKey={firstSeries.key} name={firstSeries.label} stroke="#64748b" tick={{ fontSize: 11 }} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  border: "1px solid #334155",
                  borderRadius: "10px",
                  color: "#f8fafc",
                }}
              />
              <Scatter name={firstSeries.label} data={rows} fill="#6366f1" />
            </ScatterChart>
          </ResponsiveContainer>
        </div>
      );
    }

    // Default: Bar / Grouped Bar
    return (
      <div className="h-80 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows.slice(0, 30)} margin={{ top: 10, right: 20, left: 6, bottom: 16 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
            <XAxis
              dataKey={chart.x_key || columns[0]}
              stroke="#64748b"
              tick={{ fontSize: 11 }}
              interval={0}
              angle={rows.length > 7 ? -20 : 0}
              textAnchor={rows.length > 7 ? "end" : "middle"}
              height={rows.length > 7 ? 56 : 30}
              tickFormatter={(v) => compactAxis(v, "text")}
            />
            <YAxis
              yAxisId="left"
              stroke="#64748b"
              tick={{ fontSize: 11 }}
              tickFormatter={(v) => compactAxis(v, chart.value_format)}
            />
            {needsDualAxis && (
              <YAxis
                yAxisId="right"
                orientation="right"
                stroke="#64748b"
                tick={{ fontSize: 11 }}
                tickFormatter={(v) => compactAxis(v, "number")}
              />
            )}
            <Tooltip
              contentStyle={{
                backgroundColor: "#0f172a",
                border: "1px solid #334155",
                borderRadius: "10px",
                color: "#f8fafc",
              }}
              formatter={(v: unknown) => formatValue(v, chart.value_format)}
            />
            <Legend />
            {chart.y_keys.map((s, idx) => (
              <Bar
                key={s.key}
                yAxisId={secondaryKeys.has(s.key) ? "right" : "left"}
                dataKey={s.key}
                name={s.label}
                fill={s.color || COLORS[idx % COLORS.length]}
                radius={[6, 6, 0, 0]}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    );
  };

  return (
    <div>
      {canChart && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="text-xs font-medium text-slate-400">
            Recommended: <span className="text-indigo-300 uppercase">{chart.chart_type}</span>
          </div>
          <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950/70 p-0.5 text-xs">
            {[
              { id: "auto", label: "Auto", icon: null },
              { id: "bar", label: "Bar", icon: BarChart3 },
              { id: "line", label: "Line", icon: LineIcon },
              { id: "area", label: "Area", icon: TrendingUp },
              { id: "pie", label: "Pie", icon: PieIcon },
              { id: "table", label: "Table", icon: Table2 },
            ].map((opt) => {
              const Icon = opt.icon;
              const active = overrideType === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setOverrideType(opt.id)}
                  className={`flex items-center gap-1 rounded-md px-2.5 py-1 transition ${
                    active
                      ? "bg-indigo-600 text-white shadow-sm"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {Icon && <Icon className="h-3.5 w-3.5" />}
                  {opt.label}
                </button>
              );
            })}
          </div>
        </div>
      )}
      {renderChartBody()}
    </div>
  );
}
