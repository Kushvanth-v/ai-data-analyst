import { BookOpen, Database, Sparkles } from "lucide-react";
import type { RetrievedContext } from "../types";

const BADGE_STYLE: Record<RetrievedContext["source_type"], string> = {
  schema: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
  glossary: "bg-indigo-500/15 text-indigo-300 border-indigo-500/30",
  few_shot: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
};

export function RagInspector({ contexts }: { contexts: RetrievedContext[] }) {
  if (!contexts.length) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-6 text-center text-xs text-slate-400">
        No RAG context chunks retrieved for this query.
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
        <span>
          Hybrid Retrieval combines <strong className="text-slate-200">Dense Vector Cosine</strong> +{" "}
          <strong className="text-slate-200">BM25 Lexical</strong> via{" "}
          <strong className="text-indigo-300">Reciprocal Rank Fusion (RRF)</strong>.
        </span>
        <span className="font-mono text-[11px] text-slate-500">Top {contexts.length} chunks</span>
      </div>

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        {contexts.map((ctx) => {
          const Icon =
            ctx.source_type === "schema"
              ? Database
              : ctx.source_type === "glossary"
              ? BookOpen
              : Sparkles;
          return (
            <div
              key={ctx.chunk_id}
              className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-950/70 p-3.5"
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${
                      BADGE_STYLE[ctx.source_type]
                    }`}
                  >
                    <Icon className="h-3 w-3" />
                    {ctx.source_type.replace("_", " ")}
                  </span>
                  <div className="flex items-center gap-2 font-mono text-[10px] text-slate-400">
                    <span title="Reciprocal Rank Fusion Score" className="text-indigo-300">
                      RRF {ctx.rrf_score.toFixed(4)}
                    </span>
                    <span>Vec {ctx.vector_score.toFixed(2)}</span>
                    <span>BM25 {ctx.lexical_score.toFixed(2)}</span>
                  </div>
                </div>
                <h4 className="mt-2 text-xs font-semibold text-slate-100">{ctx.title}</h4>
                <pre className="mt-1.5 max-h-36 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-900/90 p-2.5 font-mono text-[11px] leading-relaxed text-slate-300">
                  {ctx.content}
                </pre>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
