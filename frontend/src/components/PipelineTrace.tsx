import { CheckCircle2, RefreshCw, AlertCircle } from "lucide-react";
import type { PipelineStep } from "../types";

export function PipelineTrace({
  steps,
  totalLatencyMs,
}: {
  steps: PipelineStep[];
  totalLatencyMs: number;
}) {
  if (!steps.length) return null;

  return (
    <div className="rounded-xl border border-slate-800/90 bg-slate-900/50 p-3.5">
      <div className="mb-2.5 flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
          Agentic Execution Pipeline
        </span>
        <span className="rounded-full bg-emerald-500/10 px-2.5 py-0.5 font-mono text-[11px] text-emerald-300">
          Total: {totalLatencyMs.toFixed(0)} ms
        </span>
      </div>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-5">
        {steps.map((step, idx) => (
          <div
            key={idx}
            className="flex flex-col justify-between rounded-lg border border-slate-800/80 bg-slate-950/60 p-2.5"
          >
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-1.5">
                {step.status === "repaired" ? (
                  <RefreshCw className="h-3.5 w-3.5 shrink-0 text-amber-400" />
                ) : step.status === "failed" ? (
                  <AlertCircle className="h-3.5 w-3.5 shrink-0 text-rose-400" />
                ) : (
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
                )}
                <span className="text-xs font-medium text-slate-200 leading-tight">{step.name}</span>
              </div>
              <span className="shrink-0 font-mono text-[10px] text-slate-400">
                {step.duration_ms}ms
              </span>
            </div>
            <p className="mt-1.5 text-[11px] leading-snug text-slate-400">{step.detail}</p>
          </div>
        ))}
      </div>
    </div>
  );
}
