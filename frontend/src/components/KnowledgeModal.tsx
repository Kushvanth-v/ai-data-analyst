import { useEffect, useState } from "react";
import { BookOpen, Plus, Search, Trash2, Upload, X } from "lucide-react";
import { api } from "../api";
import type { KnowledgeChunk, RetrievedContext } from "../types";

interface Props {
  open: boolean;
  onClose: () => void;
  onUpdated: () => void;
}

export function KnowledgeModal({ open, onClose, onUpdated }: Props) {
  const [chunks, setChunks] = useState<KnowledgeChunk[]>([]);
  const [filter, setFilter] = useState<string>("all");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [searchQ, setSearchQ] = useState("");
  const [searchResults, setSearchResults] = useState<RetrievedContext[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadChunks = async () => {
    try {
      const data = await api.getKnowledgeChunks(filter === "all" ? undefined : filter);
      setChunks(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load chunks");
    }
  };

  useEffect(() => {
    if (open) {
      loadChunks();
      setSearchResults(null);
    }
  }, [open, filter]);

  if (!open) return null;

  const handleAddGlossary = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || !content.trim()) return;
    setBusy(true);
    setError("");
    try {
      await api.addGlossary(title.trim(), content.trim());
      setTitle("");
      setContent("");
      await loadChunks();
      onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to index glossary entry");
    } finally {
      setBusy(false);
    }
  };

  const handleUploadDoc = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setError("");
    try {
      await api.uploadKnowledgeDoc(file);
      await loadChunks();
      onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setBusy(false);
      e.target.value = "";
    }
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!searchQ.trim()) {
      setSearchResults(null);
      return;
    }
    setBusy(true);
    try {
      const res = await api.searchKnowledge(searchQ.trim(), 6);
      setSearchResults(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (id: string) => {
    await api.deleteChunk(id);
    await loadChunks();
    onUpdated();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border border-slate-800 bg-[#0d1320] shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-500/15 text-indigo-400">
              <BookOpen className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-white">RAG Knowledge Base & Vector Store</h2>
              <p className="text-xs text-slate-400">
                Indexed table schemas, business metric definitions, and verified few-shot SQL exemplars
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto p-6">
          {error && (
            <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {error}
            </div>
          )}

          {/* Live Hybrid RAG Search Tester */}
          <form onSubmit={handleSearch} className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
            <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400">
              Test Hybrid RAG Retrieval (Vector + BM25 RRF)
            </label>
            <div className="mt-2 flex gap-2">
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-500" />
                <input
                  value={searchQ}
                  onChange={(e) => setSearchQ(e.target.value)}
                  placeholder="e.g. How is ARR or Net Revenue calculated?"
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 py-2 pr-3 pl-9 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                />
              </div>
              <button
                type="submit"
                disabled={busy}
                className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
              >
                Retrieve
              </button>
              {searchResults && (
                <button
                  type="button"
                  onClick={() => {
                    setSearchResults(null);
                    setSearchQ("");
                  }}
                  className="rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-300 hover:bg-slate-800"
                >
                  Reset
                </button>
              )}
            </div>

            {searchResults && (
              <div className="mt-3 space-y-2">
                {searchResults.map((hit) => (
                  <div key={hit.chunk_id} className="rounded-lg border border-slate-800 bg-slate-950/80 p-3">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-indigo-300">
                        [{hit.source_type.toUpperCase()}] {hit.title}
                      </span>
                      <span className="font-mono text-[11px] text-slate-400">
                        RRF {hit.rrf_score.toFixed(4)} | Vec {hit.vector_score.toFixed(2)} | BM25{" "}
                        {hit.lexical_score.toFixed(2)}
                      </span>
                    </div>
                    <p className="mt-1 line-clamp-3 text-xs text-slate-300">{hit.content}</p>
                  </div>
                ))}
              </div>
            )}
          </form>

          {/* Add New Metric Definition / Business Rule */}
          <form onSubmit={handleAddGlossary} className="rounded-xl border border-slate-800 bg-slate-900/40 p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Add Business Rule or Metric Formula
              </span>
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800">
                <Upload className="h-3.5 w-3.5 text-cyan-400" />
                Upload .md / .txt
                <input type="file" accept=".md,.txt" className="hidden" onChange={handleUploadDoc} />
              </label>
            </div>
            <div className="mt-3 grid gap-2.5">
              <input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Rule Title (e.g., Net Dollar Retention Definition)"
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
              />
              <textarea
                value={content}
                onChange={(e) => setContent(e.target.value)}
                rows={3}
                placeholder="Explain SQL formulas, table relationships, or domain filters so the AI analyst grounds every answer..."
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
              />
              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={busy || !title.trim() || !content.trim()}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Index into RAG Store
                </button>
              </div>
            </div>
          </form>

          {/* Indexed Chunks Browser */}
          <div>
            <div className="mb-3 flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Indexed Chunks ({chunks.length})
              </span>
              <div className="flex gap-1 rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-xs">
                {["all", "schema", "glossary", "few_shot"].map((t) => (
                  <button
                    key={t}
                    type="button"
                    onClick={() => setFilter(t)}
                    className={`rounded-md px-2.5 py-1 capitalize ${
                      filter === t ? "bg-indigo-600 text-white" : "text-slate-400 hover:text-white"
                    }`}
                  >
                    {t.replace("_", " ")}
                  </button>
                ))}
              </div>
            </div>

            <div className="space-y-2">
              {chunks.map((chunk) => (
                <div
                  key={chunk.id}
                  className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[10px] uppercase text-indigo-300">
                        {chunk.source_type}
                      </span>
                      <span className="text-xs font-semibold text-slate-100">{chunk.title}</span>
                    </div>
                    {chunk.source_type !== "schema" && (
                      <button
                        type="button"
                        onClick={() => handleDelete(chunk.id)}
                        className="rounded p-1 text-slate-500 hover:bg-slate-800 hover:text-rose-400"
                        title="Remove chunk"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                  <pre className="mt-2 max-h-28 overflow-auto whitespace-pre-wrap font-mono text-[11px] text-slate-400">
                    {chunk.content}
                  </pre>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
