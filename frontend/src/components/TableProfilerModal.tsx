import { useEffect, useState } from "react";
import { Database, X } from "lucide-react";
import { api } from "../api";
import type { TableInfo, TablePreview } from "../types";

interface Props {
  table: TableInfo | null;
  onClose: () => void;
}

export function TableProfilerModal({ table, onClose }: Props) {
  const [tab, setTab] = useState<"profile" | "preview">("profile");
  const [preview, setPreview] = useState<TablePreview | null>(null);

  useEffect(() => {
    if (!table) return;
    setTab("profile");
    api.previewTable(table.name, 40).then(setPreview).catch(() => setPreview(null));
  }, [table]);

  if (!table) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex max-h-[88vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border border-slate-800 bg-[#0d1320] shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-emerald-500/15 text-emerald-400">
              <Database className="h-5 w-5" />
            </div>
            <div>
              <h2 className="font-mono text-sm font-semibold text-white">{table.name}</h2>
              <p className="text-xs text-slate-400">
                {table.row_count.toLocaleString()} rows • {table.column_count} columns •{" "}
                {table.description || table.dataset_group}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <div className="flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setTab("profile")}
                className={`rounded-md px-3 py-1 ${
                  tab === "profile" ? "bg-indigo-600 text-white" : "text-slate-400 hover:text-white"
                }`}
              >
                Column Profiler
              </button>
              <button
                type="button"
                onClick={() => setTab("preview")}
                className={`rounded-md px-3 py-1 ${
                  tab === "preview" ? "bg-indigo-600 text-white" : "text-slate-400 hover:text-white"
                }`}
              >
                Sample Rows
              </button>
            </div>
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-auto p-6">
          {tab === "profile" ? (
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="pb-2.5 pr-4 font-semibold">Column</th>
                  <th className="pb-2.5 pr-4 font-semibold">DuckDB Type</th>
                  <th className="pb-2.5 pr-4 font-semibold">Distinct</th>
                  <th className="pb-2.5 pr-4 font-semibold">Null %</th>
                  <th className="pb-2.5 pr-4 font-semibold">Range / Mean</th>
                  <th className="pb-2.5 font-semibold">Sample Values</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {table.columns.map((col) => (
                  <tr key={col.name} className="hover:bg-slate-900/50">
                    <td className="py-2.5 pr-4 font-mono font-medium text-indigo-300">{col.name}</td>
                    <td className="py-2.5 pr-4 font-mono text-slate-400">{col.dtype}</td>
                    <td className="py-2.5 pr-4 text-slate-300">{col.distinct_count}</td>
                    <td className="py-2.5 pr-4 text-slate-300">{col.null_pct}%</td>
                    <td className="py-2.5 pr-4 font-mono text-[11px] text-slate-400">
                      {col.min_value !== null ? `${col.min_value} .. ${col.max_value}` : "—"}
                      {col.mean_value !== null ? ` (μ=${col.mean_value})` : ""}
                    </td>
                    <td className="py-2.5 text-slate-400">
                      {col.sample_values.slice(0, 4).map((v) => String(v)).join(", ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : preview ? (
            <div className="overflow-auto rounded-lg border border-slate-800">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-900 text-slate-300">
                  <tr>
                    {preview.columns.map((c) => (
                      <th key={c} className="border-b border-slate-800 px-3 py-2 font-mono font-semibold">
                        {c}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {preview.rows.map((row, idx) => (
                    <tr key={idx} className="hover:bg-slate-900/50">
                      {preview.columns.map((c) => (
                        <td key={c} className="whitespace-nowrap px-3 py-2 text-slate-300">
                          {row[c] === null || row[c] === undefined ? (
                            <span className="text-slate-600">null</span>
                          ) : (
                            String(row[c])
                          )}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="py-12 text-center text-xs text-slate-400">Loading rows...</div>
          )}
        </div>
      </div>
    </div>
  );
}
