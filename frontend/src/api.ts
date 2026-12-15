import type {
  AnalyzeResponse,
  KnowledgeChunk,
  QueryHistoryItem,
  RetrievedContext,
  SettingsResponse,
  TableInfo,
  TablePreview,
} from "./types";

const API_BASE = "/api";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init);
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) message = String(data.detail);
    } catch {
      // ignore json parse failure
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getTables: () => request<TableInfo[]>("/datasets/tables"),

  uploadDataset: async (file: File, description = "") => {
    const form = new FormData();
    form.append("file", file);
    form.append("description", description);
    return request<TableInfo[]>("/datasets/upload", { method: "POST", body: form });
  },

  loadSample: (sample: "saas" | "ecommerce") =>
    request<{ dataset_group: string; tables: string[]; sample_questions: string[] }>(
      `/datasets/sample/${sample}?replace_existing=true`,
      { method: "POST" }
    ),

  previewTable: (tableName: string, limit = 50) =>
    request<TablePreview>(`/datasets/tables/${encodeURIComponent(tableName)}/preview?limit=${limit}`),

  deleteTable: (tableName: string) =>
    request<{ deleted: string }>(`/datasets/tables/${encodeURIComponent(tableName)}`, {
      method: "DELETE",
    }),

  getKnowledgeChunks: (sourceType?: string) =>
    request<KnowledgeChunk[]>(
      sourceType ? `/knowledge/chunks?source_type=${encodeURIComponent(sourceType)}` : "/knowledge/chunks"
    ),

  addGlossary: (title: string, content: string, tableName?: string) =>
    request<KnowledgeChunk[]>("/knowledge/glossary", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, content, table_name: tableName || null }),
    }),

  uploadKnowledgeDoc: async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<KnowledgeChunk[]>("/knowledge/upload", { method: "POST", body: form });
  },

  searchKnowledge: (query: string, topK = 6) =>
    request<RetrievedContext[]>("/knowledge/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, top_k: topK }),
    }),

  deleteChunk: (chunkId: string) =>
    request<{ deleted: string }>(`/knowledge/chunks/${encodeURIComponent(chunkId)}`, {
      method: "DELETE",
    }),

  analyze: (
    question: string,
    conversationHistory: { role: string; content: string }[] = [],
    tableNames?: string[]
  ) =>
    request<AnalyzeResponse>("/analyze/query", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        conversation_history: conversationHistory,
        table_names: tableNames && tableNames.length > 0 ? tableNames : null,
      }),
    }),

  runCustomSql: (sql: string, question = "Custom SQL Query") =>
    request<AnalyzeResponse>("/analyze/sql", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sql, question }),
    }),

  verifyQuery: (queryId: string, question: string, sql: string, tableName?: string) =>
    request<{ verified: boolean; chunk_id: string }>("/analyze/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query_id: queryId, question, sql, table_name: tableName || null }),
    }),

  getHistory: () => request<QueryHistoryItem[]>("/analyze/history"),

  exportCsv: async (sql: string) => {
    const res = await fetch(`${API_BASE}/analyze/export-csv`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sql, question: "Export" }),
    });
    if (!res.ok) throw new Error("Failed to export CSV");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "datamind_export.csv";
    a.click();
    URL.revokeObjectURL(url);
  },

  getSettings: () => request<SettingsResponse>("/settings"),

  updateSettings: (payload: Record<string, string>) =>
    request<SettingsResponse>("/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
};
