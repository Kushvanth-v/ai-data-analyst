import { useEffect, useState } from "react";
import { Cpu, Save, X } from "lucide-react";
import { api } from "../api";
import type { SettingsResponse } from "../types";

interface Props {
  open: boolean;
  onClose: () => void;
  onSaved: (s: SettingsResponse) => void;
}

export function SettingsModal({ open, onClose, onSaved }: Props) {
  const [settings, setSettings] = useState<SettingsResponse | null>(null);
  const [provider, setProvider] = useState<SettingsResponse["llm_provider"]>("auto");
  const [openaiKey, setOpenaiKey] = useState("");
  const [openaiModel, setOpenaiModel] = useState("gpt-4o-mini");
  const [geminiKey, setGeminiKey] = useState("");
  const [geminiModel, setGeminiModel] = useState("gemini-2.5-flash");
  const [ollamaUrl, setOllamaUrl] = useState("http://localhost:11434/v1");
  const [ollamaModel, setOllamaModel] = useState("qwen2.5-coder:7b");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    api.getSettings().then((s) => {
      setSettings(s);
      setProvider(s.llm_provider);
      setOpenaiModel(s.openai_model);
      setGeminiModel(s.gemini_model);
      setOllamaUrl(s.ollama_base_url);
      setOllamaModel(s.ollama_model);
    });
  }, [open]);

  if (!open) return null;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const updated = await api.updateSettings({
        llm_provider: provider,
        openai_api_key: openaiKey,
        openai_model: openaiModel,
        gemini_api_key: geminiKey,
        gemini_model: geminiModel,
        ollama_base_url: ollamaUrl,
        ollama_model: ollamaModel,
      });
      onSaved(updated);
      onClose();
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <form
        onSubmit={handleSave}
        className="w-full max-w-lg overflow-hidden rounded-2xl border border-slate-800 bg-[#0d1320] shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-cyan-500/15 text-cyan-400">
              <Cpu className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-white">LLM & RAG Provider Settings</h2>
              <p className="text-xs text-slate-400">
                Active: {settings?.active_model_label || "Loading..."}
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

        <div className="space-y-4 p-6 text-sm">
          <div>
            <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400">
              Execution Mode
            </label>
            <select
              value={provider}
              onChange={(e) => setProvider(e.target.value as SettingsResponse["llm_provider"])}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
            >
              <option value="auto">Auto (OpenAI → Gemini → Local Semantic SQL)</option>
              <option value="openai">OpenAI (GPT-4o / GPT-4o-mini + Embeddings)</option>
              <option value="gemini">Google Gemini (Gemini 2.5 Flash/Pro + Embeddings)</option>
              <option value="ollama">Ollama Local LLM (OpenAI-compatible endpoint)</option>
              <option value="local">Built-in Local Semantic SQL + Hybrid RAG (No API Key)</option>
            </select>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-3.5 space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-200">OpenAI</span>
              <span className="text-[11px] text-slate-400">
                {settings?.has_openai_key ? "Key configured" : "Not configured"}
              </span>
            </div>
            <input
              type="password"
              value={openaiKey}
              onChange={(e) => setOpenaiKey(e.target.value)}
              placeholder="sk-... (leave blank to keep existing)"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
            <input
              value={openaiModel}
              onChange={(e) => setOpenaiModel(e.target.value)}
              placeholder="gpt-4o-mini"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-3.5 space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-200">Google Gemini</span>
              <span className="text-[11px] text-slate-400">
                {settings?.has_gemini_key ? "Key configured" : "Not configured"}
              </span>
            </div>
            <input
              type="password"
              value={geminiKey}
              onChange={(e) => setGeminiKey(e.target.value)}
              placeholder="AIza... (leave blank to keep existing)"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
            <input
              value={geminiModel}
              onChange={(e) => setGeminiModel(e.target.value)}
              placeholder="gemini-2.5-flash"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-3.5 space-y-2.5">
            <span className="block text-xs font-semibold text-slate-200">Ollama (Local Open-Weight LLM)</span>
            <input
              value={ollamaUrl}
              onChange={(e) => setOllamaUrl(e.target.value)}
              placeholder="http://localhost:11434/v1"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
            <input
              value={ollamaModel}
              onChange={(e) => setOllamaModel(e.target.value)}
              placeholder="qwen2.5-coder:7b"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>
        </div>

        <div className="flex justify-end gap-2 border-t border-slate-800 px-6 py-4">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-700 px-4 py-2 text-xs font-medium text-slate-300 hover:bg-slate-800"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500"
          >
            <Save className="h-3.5 w-3.5" />
            Apply Configuration
          </button>
        </div>
      </form>
    </div>
  );
}
