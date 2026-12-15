import { useEffect, useState } from "react";
import {
  Activity,
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  Code2,
  Copy,
  Database,
  Download,
  Eye,
  History,
  Layers,
  Play,
  Send,
  Settings,
  Sparkles,
  ThumbsUp,
  Trash2,
  Upload,
} from "lucide-react";
import { api } from "./api";
import { ChartRenderer } from "./components/ChartRenderer";
import { KnowledgeModal } from "./components/KnowledgeModal";
import { PipelineTrace } from "./components/PipelineTrace";
import { RagInspector } from "./components/RagInspector";
import { SettingsModal } from "./components/SettingsModal";
import { TableProfilerModal } from "./components/TableProfilerModal";
import type {
  AnalyzeResponse,
  QueryHistoryItem,
  SettingsResponse,
  TableInfo,
} from "./types";

const SAAS_PROMPTS = [
  "Show monthly MRR and Net Revenue Retention trend over time",
  "Break down active MRR and account count by plan tier",
  "Which acquisition channel has the best LTV to CAC ratio?",
  "What are the top churn reasons and average product usage score?",
  "Compare total ARR and average NPS score across regions",
];

const ECOM_PROMPTS = [
  "What is total net revenue and order count by category?",
  "Show monthly revenue trend excluding cancelled orders",
  "Which region has the highest return rate and average delivery days?",
  "Show top 10 products by gross profit",
];

export function App() {
  const [tables, setTables] = useState<TableInfo[]>([]);
  const [expandedTable, setExpandedTable] = useState<string | null>(null);
  const [selectedTables, setSelectedTables] = useState<string[]>([]);
  const [history, setHistory] = useState<QueryHistoryItem[]>([]);
  const [settings, setSettings] = useState<SettingsResponse | null>(null);
  const [chunkCount, setChunkCount] = useState<number>(0);

  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<AnalyzeResponse | null>(null);
  const [activeTab, setActiveTab] = useState<"chart" | "sql" | "rag" | "table">("chart");
  const [editableSql, setEditableSql] = useState("");
  const [copiedSql, setCopiedSql] = useState(false);
  const [verifiedIds, setVerifiedIds] = useState<Set<string>>(new Set());

  const [knowledgeOpen, setKnowledgeOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [profilerTable, setProfilerTable] = useState<TableInfo | null>(null);

  const refreshWorkspace = async () => {
    try {
      const [tbls, hist, cfg, chunks] = await Promise.all([
        api.getTables(),
        api.getHistory(),
        api.getSettings(),
        api.getKnowledgeChunks(),
      ]);
      setTables(tbls);
      setHistory(hist);
      setSettings(cfg);
      setChunkCount(chunks.length);
      if (tbls.length > 0 && !expandedTable) {
        setExpandedTable(tbls[0].name);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to connect to FastAPI backend");
    }
  };

  useEffect(() => {
    refreshWorkspace();
  }, []);

  const hasSaas = tables.some((t) => t.name.startsWith("saas_"));
  const hasEcom = tables.some((t) => t.name.startsWith("ecom_"));
  const suggestedPrompts = hasEcom && !hasSaas
    ? ECOM_PROMPTS
    : hasSaas
    ? SAAS_PROMPTS
    : tables.length > 0
    ? [
        `Summarize key metrics in ${tables[0].name}`,
        `Show top 10 rows from ${tables[0].name}`,
        `Analyze breakdown across categories in ${tables[0].name}`,
      ]
    : [];

  const runAnalysis = async (promptText: string) => {
    const q = promptText.trim();
    if (!q || loading) return;
    setQuestion(q);
    setLoading(true);
    setError("");
    try {
      const convHistory = result
        ? [
            { role: "user", content: result.question },
            { role: "assistant", content: result.insight },
          ]
        : [];
      const res = await api.analyze(q, convHistory, selectedTables);
      setResult(res);
      setEditableSql(res.sql);
      setActiveTab("chart");
      const hist = await api.getHistory();
      setHistory(hist);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Analysis failed");
    } finally {
      setLoading(false);
    }
  };

  const handleRunCustomSql = async () => {
    if (!editableSql.trim() || loading) return;
    setLoading(true);
    setError("");
    try {
      const res = await api.runCustomSql(editableSql, result?.question || "Custom SQL Query");
      setResult(res);
      setEditableSql(res.sql);
      setActiveTab("chart");
      const hist = await api.getHistory();
      setHistory(hist);
    } catch (e) {
      setError(e instanceof Error ? e.message : "SQL execution failed");
    } finally {
      setLoading(false);
    }
  };

  const handleUploadDataset = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setLoading(true);
    setError("");
    try {
      const uploaded = await api.uploadDataset(file);
      await refreshWorkspace();
      if (uploaded.length > 0) {
        setExpandedTable(uploaded[0].name);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Dataset upload failed");
    } finally {
      setLoading(false);
      e.target.value = "";
    }
  };

  const handleLoadSample = async (sample: "saas" | "ecommerce") => {
    setLoading(true);
    setError("");
    setResult(null);
    setSelectedTables([]);
    try {
      const out = await api.loadSample(sample);
      await refreshWorkspace();
      if (out.tables?.length) {
        setExpandedTable(out.tables[0]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load sample dataset");
    } finally {
      setLoading(false);
    }
  };

  const handleDeleteTable = async (name: string) => {
    await api.deleteTable(name);
    setSelectedTables((prev) => prev.filter((t) => t !== name));
    await refreshWorkspace();
  };

  const handleVerifyQuery = async () => {
    if (!result) return;
    try {
      await api.verifyQuery(result.query_id, result.question, result.sql, tables[0]?.name);
      setVerifiedIds((prev) => new Set(prev).add(result.query_id));
      await refreshWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification failed");
    }
  };

  const handleCopySql = async () => {
    if (!result) return;
    await navigator.clipboard.writeText(result.sql);
    setCopiedSql(true);
    setTimeout(() => setCopiedSql(false), 1800);
  };

  const toggleTableScope = (name: string) => {
    setSelectedTables((prev) =>
      prev.includes(name) ? prev.filter((item) => item !== name) : [...prev, name]
    );
  };

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-[#090d16] text-slate-100">
      {/* Top Navigation Bar */}
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-slate-800/90 bg-[#0c1220]/90 px-5 py-3 backdrop-blur">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-cyan-500 shadow-lg shadow-indigo-500/20">
            <Sparkles className="h-5 w-5 text-white" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-sm font-bold tracking-tight text-white sm:text-base">
                DataMind AI
              </h1>
              <span className="rounded-full border border-indigo-500/30 bg-indigo-500/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-indigo-300">
                NL Data Analyst
              </span>
            </div>
            <p className="text-[11px] text-slate-400">
              Hybrid RAG (Vector + BM25 RRF) • AST-Guarded Text-to-SQL • DuckDB Engine
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="hidden items-center rounded-lg border border-slate-800 bg-slate-950/70 p-0.5 text-xs sm:flex">
            <button
              type="button"
              onClick={() => handleLoadSample("saas")}
              className={`rounded-md px-2.5 py-1.5 transition ${
                hasSaas
                  ? "bg-indigo-600/90 font-medium text-white"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              SaaS Sample
            </button>
            <button
              type="button"
              onClick={() => handleLoadSample("ecommerce")}
              className={`rounded-md px-2.5 py-1.5 transition ${
                hasEcom && !hasSaas
                  ? "bg-indigo-600/90 font-medium text-white"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              E-Commerce Sample
            </button>
          </div>

          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800">
            <Upload className="h-3.5 w-3.5 text-cyan-400" />
            Upload CSV / XLSX
            <input
              type="file"
              accept=".csv,.xlsx,.xls,.json"
              className="hidden"
              onChange={handleUploadDataset}
            />
          </label>

          <button
            type="button"
            onClick={() => setKnowledgeOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-indigo-500/50 hover:bg-slate-800"
          >
            <BookOpen className="h-3.5 w-3.5 text-indigo-400" />
            RAG Store
            <span className="rounded bg-indigo-500/20 px-1.5 py-0.5 font-mono text-[10px] text-indigo-300">
              {chunkCount}
            </span>
          </button>

          <button
            type="button"
            onClick={() => setSettingsOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-cyan-500/50 hover:bg-slate-800"
          >
            <Settings className="h-3.5 w-3.5 text-emerald-400" />
            <span className="max-w-[170px] truncate">
              {settings?.active_model_label || "AI Settings"}
            </span>
          </button>
        </div>
      </header>

      {/* Main Split Layout */}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        {/* Left Sidebar: Schema Explorer + Query History */}
        <aside className="hidden w-76 shrink-0 flex-col border-r border-slate-800/90 bg-[#0b101b] lg:flex">
          <div className="flex items-center justify-between border-b border-slate-800/80 px-4 py-3">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
              <Database className="h-3.5 w-3.5 text-cyan-400" />
              DuckDB Tables ({tables.length})
            </div>
            {selectedTables.length > 0 && (
              <button
                type="button"
                onClick={() => setSelectedTables([])}
                className="text-[11px] text-indigo-400 hover:text-indigo-300"
              >
                Clear scope ({selectedTables.length})
              </button>
            )}
          </div>

          <div className="flex-1 space-y-2 overflow-y-auto p-3">
            {tables.map((tbl) => {
              const isExpanded = expandedTable === tbl.name;
              const isScoped = selectedTables.includes(tbl.name);
              return (
                <div
                  key={tbl.name}
                  className={`rounded-xl border transition ${
                    isScoped
                      ? "border-indigo-500/50 bg-indigo-950/20"
                      : "border-slate-800/80 bg-slate-900/40"
                  }`}
                >
                  <div className="flex items-center justify-between px-3 py-2.5">
                    <button
                      type="button"
                      onClick={() => setExpandedTable(isExpanded ? null : tbl.name)}
                      className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
                    >
                      {isExpanded ? (
                        <ChevronDown className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                      )}
                      <div className="min-w-0">
                        <div className="truncate font-mono text-xs font-semibold text-slate-100">
                          {tbl.name}
                        </div>
                        <div className="text-[10px] text-slate-400">
                          {tbl.row_count.toLocaleString()} rows • {tbl.column_count} cols
                        </div>
                      </div>
                    </button>

                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => toggleTableScope(tbl.name)}
                        title="Scope queries to this table"
                        className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                          isScoped
                            ? "bg-indigo-600 text-white"
                            : "bg-slate-800 text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        {isScoped ? "Scoped" : "Scope"}
                      </button>
                      <button
                        type="button"
                        onClick={() => setProfilerTable(tbl)}
                        title="Profile columns & preview rows"
                        className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-cyan-300"
                      >
                        <Eye className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDeleteTable(tbl.name)}
                        title="Drop table"
                        className="rounded p-1 text-slate-500 hover:bg-slate-800 hover:text-rose-400"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>

                  {isExpanded && (
                    <div className="border-t border-slate-800/70 px-3 py-2 space-y-1">
                      {tbl.columns.map((c) => (
                        <div
                          key={c.name}
                          className="flex items-center justify-between text-[11px]"
                        >
                          <span className="truncate font-mono text-slate-300">{c.name}</span>
                          <span className="ml-2 shrink-0 font-mono text-[10px] text-slate-500">
                            {c.dtype}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}

            {history.length > 0 && (
              <div className="pt-4">
                <div className="mb-2 flex items-center gap-1.5 px-1 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  <History className="h-3.5 w-3.5 text-indigo-400" />
                  Recent Analyses
                </div>
                <div className="space-y-1.5">
                  {history.slice(0, 10).map((item) => (
                    <button
                      key={item.query_id}
                      type="button"
                      onClick={() => runAnalysis(item.question)}
                      className="w-full rounded-lg border border-slate-800/70 bg-slate-900/30 p-2.5 text-left transition hover:border-slate-700 hover:bg-slate-900"
                    >
                      <div className="line-clamp-2 text-xs text-slate-200">{item.question}</div>
                      <div className="mt-1 flex items-center justify-between text-[10px] text-slate-500">
                        <span>{item.row_count} rows • {item.chart_type}</span>
                        {(item.verified || verifiedIds.has(item.query_id)) && (
                          <span className="text-emerald-400">★ RAG Verified</span>
                        )}
                      </div>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        </aside>

        {/* Main Analytical Workspace */}
        <main className="flex min-w-0 flex-1 flex-col overflow-y-auto p-4 sm:p-6">
          <div className="mx-auto w-full max-w-6xl space-y-5">
            {/* Natural Language Prompt Box */}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                runAnalysis(question);
              }}
              className="rounded-2xl border border-slate-800 bg-[#0d1424] p-4 shadow-xl shadow-black/25"
            >
              <div className="flex flex-col gap-3 sm:flex-row">
                <div className="relative flex-1">
                  <input
                    value={question}
                    onChange={(e) => setQuestion(e.target.value)}
                    placeholder="Ask a data question in plain English (e.g. 'Break down active MRR by plan tier' or 'Which channel has best LTV:CAC?')"
                    className="w-full rounded-xl border border-slate-700/90 bg-slate-950/90 px-4 py-3 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 focus:outline-none"
                  />
                </div>
                <button
                  type="submit"
                  disabled={loading || !question.trim()}
                  className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-cyan-600 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-600/20 transition hover:from-indigo-500 hover:to-cyan-500 disabled:opacity-50"
                >
                  {loading ? (
                    <>
                      <Activity className="h-4 w-4 animate-spin" />
                      Analyzing...
                    </>
                  ) : (
                    <>
                      <Send className="h-4 w-4" />
                      Analyze Data
                    </>
                  )}
                </button>
              </div>

              {suggestedPrompts.length > 0 && (
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <span className="text-[11px] font-medium text-slate-500">Try asking:</span>
                  {suggestedPrompts.map((p) => (
                    <button
                      key={p}
                      type="button"
                      onClick={() => runAnalysis(p)}
                      className="rounded-full border border-slate-800 bg-slate-900/80 px-3 py-1 text-xs text-slate-300 transition hover:border-indigo-500/40 hover:bg-indigo-500/10 hover:text-indigo-200"
                    >
                      {p}
                    </button>
                  ))}
                </div>
              )}
            </form>

            {error && (
              <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
                <strong>Error:</strong> {error}
              </div>
            )}

            {/* Welcome Hero when no active result */}
            {!result && !loading && (
              <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                <div className="rounded-2xl border border-slate-800/90 bg-[#0c1220] p-5">
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-500/15 text-indigo-400">
                    <Layers className="h-5 w-5" />
                  </div>
                  <h3 className="mt-3 text-sm font-semibold text-white">
                    Hybrid RAG Context Grounding
                  </h3>
                  <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
                    Retrieves table statistics, business glossary KPI formulas, and verified
                    few-shot SQL exemplars using Dense Cosine + BM25 Reciprocal Rank Fusion.
                  </p>
                </div>

                <div className="rounded-2xl border border-slate-800/90 bg-[#0c1220] p-5">
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-cyan-500/15 text-cyan-400">
                    <Code2 className="h-5 w-5" />
                  </div>
                  <h3 className="mt-3 text-sm font-semibold text-white">
                    AST-Guarded Self-Healing SQL
                  </h3>
                  <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
                    Every query is parsed via <code className="text-cyan-300">sqlglot</code> to
                    block mutations or unsafe file probes before running in DuckDB—with automatic
                    LLM error-repair retries.
                  </p>
                </div>

                <div className="rounded-2xl border border-slate-800/90 bg-[#0c1220] p-5">
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-500/15 text-emerald-400">
                    <Sparkles className="h-5 w-5" />
                  </div>
                  <h3 className="mt-3 text-sm font-semibold text-white">
                    Zero-Hallucination Executive Insights
                  </h3>
                  <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
                    Automatically computes exact DuckDB aggregate stats, selects the ideal Recharts
                    visualization, and lets you promote verified SQL into Few-Shot RAG memory.
                  </p>
                </div>
              </div>
            )}

            {/* Active Analysis Results */}
            {result && (
              <div className="space-y-4">
                {/* Executive AI Insight Card */}
                <div className="rounded-2xl border border-indigo-500/25 bg-gradient-to-br from-[#0f172a] to-[#0b1120] p-5 shadow-lg">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="flex items-center gap-2">
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-indigo-500/15 px-2.5 py-1 text-[11px] font-semibold text-indigo-300">
                        <Sparkles className="h-3.5 w-3.5" />
                        Executive AI Insight
                      </span>
                      <span className="rounded-full border border-slate-800 bg-slate-900 px-2.5 py-0.5 text-[11px] text-slate-400">
                        {result.provider_used}
                      </span>
                      {result.sql_repaired && (
                        <span className="rounded-full bg-amber-500/15 px-2.5 py-0.5 text-[11px] text-amber-300">
                          Auto-Repaired ({result.repair_attempts}x)
                        </span>
                      )}
                    </div>

                    <button
                      type="button"
                      onClick={handleVerifyQuery}
                      disabled={verifiedIds.has(result.query_id)}
                      className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                        verifiedIds.has(result.query_id)
                          ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                          : "border-slate-700 bg-slate-900 text-slate-300 hover:border-emerald-500/40 hover:text-emerald-300"
                      }`}
                    >
                      {verifiedIds.has(result.query_id) ? (
                        <>
                          <Check className="h-3.5 w-3.5" />
                          Saved to Few-Shot RAG
                        </>
                      ) : (
                        <>
                          <ThumbsUp className="h-3.5 w-3.5" />
                          Verify & Teach RAG
                        </>
                      )}
                    </button>
                  </div>

                  <p className="mt-3 text-sm leading-relaxed text-slate-100">{result.insight}</p>

                  {result.key_findings.length > 0 && (
                    <ul className="mt-3 grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                      {result.key_findings.map((f, idx) => (
                        <li
                          key={idx}
                          className="flex items-start gap-2 rounded-lg bg-slate-950/50 px-3 py-2 text-xs text-slate-300"
                        >
                          <span className="mt-0.5 h-1.5 w-1.5 shrink-0 rounded-full bg-cyan-400" />
                          <span>{f}</span>
                        </li>
                      ))}
                    </ul>
                  )}

                  {result.follow_up_questions.length > 0 && (
                    <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-800/80 pt-3">
                      <span className="text-[11px] font-medium text-slate-500">Follow-up:</span>
                      {result.follow_up_questions.map((fq) => (
                        <button
                          key={fq}
                          type="button"
                          onClick={() => runAnalysis(fq)}
                          className="rounded-lg border border-slate-800 bg-slate-900/90 px-2.5 py-1 text-xs text-cyan-300 hover:border-cyan-500/40 hover:bg-cyan-500/10"
                        >
                          → {fq}
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                {/* Agentic Pipeline Trace */}
                <PipelineTrace
                  steps={result.pipeline_steps}
                  totalLatencyMs={result.total_latency_ms}
                />

                {/* Tabbed Results Panel */}
                <div className="overflow-hidden rounded-2xl border border-slate-800 bg-[#0d1322]">
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 px-5 py-3">
                    <div className="flex gap-1 rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-xs">
                      {[
                        { id: "chart", label: "Visualization" },
                        { id: "table", label: `Data (${result.row_count})` },
                        { id: "sql", label: "SQL Workbench" },
                        { id: "rag", label: `RAG Context (${result.retrieved_context.length})` },
                      ].map((t) => (
                        <button
                          key={t.id}
                          type="button"
                          onClick={() => setActiveTab(t.id as typeof activeTab)}
                          className={`rounded-md px-3 py-1.5 font-medium transition ${
                            activeTab === t.id
                              ? "bg-indigo-600 text-white"
                              : "text-slate-400 hover:text-slate-200"
                          }`}
                        >
                          {t.label}
                        </button>
                      ))}
                    </div>

                    <button
                      type="button"
                      onClick={() => api.exportCsv(result.sql)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
                    >
                      <Download className="h-3.5 w-3.5 text-emerald-400" />
                      Export CSV
                    </button>
                  </div>

                  <div className="p-5">
                    {activeTab === "chart" && (
                      <ChartRenderer
                        chart={result.chart}
                        columns={result.columns}
                        rows={result.rows}
                      />
                    )}

                    {activeTab === "table" && (
                      <div className="max-h-[420px] overflow-auto rounded-lg border border-slate-800">
                        <table className="w-full text-left text-xs">
                          <thead className="sticky top-0 bg-slate-900 text-slate-300">
                            <tr>
                              {result.columns.map((c) => (
                                <th
                                  key={c}
                                  className="border-b border-slate-800 px-3 py-2.5 font-mono font-semibold"
                                >
                                  {c}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-800/70">
                            {result.rows.map((row, idx) => (
                              <tr key={idx} className="hover:bg-slate-900/50">
                                {result.columns.map((c) => (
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
                    )}

                    {activeTab === "sql" && (
                      <div className="space-y-3">
                        <div className="flex items-center justify-between">
                          <span className="text-xs text-slate-400">
                            Editable DuckDB SQL (validated by <code className="text-cyan-300">sqlglot</code>{" "}
                            read-only AST guard)
                          </span>
                          <div className="flex gap-2">
                            <button
                              type="button"
                              onClick={handleCopySql}
                              className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
                            >
                              {copiedSql ? (
                                <>
                                  <Check className="h-3.5 w-3.5 text-emerald-400" />
                                  Copied
                                </>
                              ) : (
                                <>
                                  <Copy className="h-3.5 w-3.5" />
                                  Copy SQL
                                </>
                              )}
                            </button>
                            <button
                              type="button"
                              onClick={handleRunCustomSql}
                              disabled={loading}
                              className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500"
                            >
                              <Play className="h-3.5 w-3.5" />
                              Run Edited SQL
                            </button>
                          </div>
                        </div>
                        <textarea
                          value={editableSql}
                          onChange={(e) => setEditableSql(e.target.value)}
                          rows={7}
                          spellCheck={false}
                          className="w-full rounded-xl border border-slate-800 bg-slate-950 p-4 font-mono text-xs leading-relaxed text-cyan-200 focus:border-indigo-500 focus:outline-none"
                        />
                      </div>
                    )}

                    {activeTab === "rag" && (
                      <RagInspector contexts={result.retrieved_context} />
                    )}
                  </div>
                </div>
              </div>
            )}
          </div>
        </main>
      </div>

      {/* Modals */}
      <KnowledgeModal
        open={knowledgeOpen}
        onClose={() => setKnowledgeOpen(false)}
        onUpdated={refreshWorkspace}
      />
      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onSaved={(cfg) => setSettings(cfg)}
      />
      <TableProfilerModal table={profilerTable} onClose={() => setProfilerTable(null)} />
    </div>
  );
}

export default App;
