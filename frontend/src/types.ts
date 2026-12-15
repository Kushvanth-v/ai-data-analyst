export interface ColumnProfile {
  name: string;
  dtype: string;
  nullable: boolean;
  null_count: number;
  null_pct: number;
  distinct_count: number;
  min_value: string | number | null;
  max_value: string | number | null;
  mean_value: number | null;
  sample_values: (string | number | boolean | null)[];
}

export interface TableInfo {
  name: string;
  dataset_group: string;
  description: string;
  row_count: number;
  column_count: number;
  columns: ColumnProfile[];
  created_at: string;
}

export interface TablePreview {
  table_name: string;
  columns: string[];
  rows: Record<string, unknown>[];
  total_rows: number;
}

export interface KnowledgeChunk {
  id: string;
  source_type: "schema" | "glossary" | "few_shot";
  title: string;
  content: string;
  table_name: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface RetrievedContext {
  chunk_id: string;
  source_type: "schema" | "glossary" | "few_shot";
  title: string;
  content: string;
  table_name: string | null;
  rrf_score: number;
  vector_score: number;
  lexical_score: number;
}

export interface PipelineStep {
  name: string;
  status: "completed" | "repaired" | "skipped" | "failed";
  duration_ms: number;
  detail: string;
}

export interface ChartSeries {
  key: string;
  label: string;
  color?: string | null;
}

export interface ChartConfig {
  chart_type: "kpi" | "bar" | "grouped_bar" | "line" | "area" | "pie" | "scatter" | "table";
  title: string;
  x_key?: string | null;
  y_keys: ChartSeries[];
  value_format: "number" | "currency" | "percent" | "text";
  kpi_cards: { label: string; value: string | number | null; format: string }[];
}

export interface AnalyzeResponse {
  query_id: string;
  question: string;
  provider_used: string;
  sql: string;
  sql_repaired: boolean;
  repair_attempts: number;
  columns: string[];
  rows: Record<string, unknown>[];
  row_count: number;
  truncated: boolean;
  chart: ChartConfig;
  insight: string;
  key_findings: string[];
  follow_up_questions: string[];
  retrieved_context: RetrievedContext[];
  pipeline_steps: PipelineStep[];
  total_latency_ms: number;
  created_at: string;
}

export interface QueryHistoryItem {
  query_id: string;
  question: string;
  sql: string;
  row_count: number;
  chart_type: string;
  provider_used: string;
  verified: boolean;
  created_at: string;
}

export interface SettingsResponse {
  llm_provider: "auto" | "openai" | "gemini" | "ollama" | "local";
  resolved_provider: string;
  active_model_label: string;
  has_openai_key: boolean;
  has_gemini_key: boolean;
  openai_model: string;
  openai_embedding_model: string;
  gemini_model: string;
  gemini_embedding_model: string;
  ollama_base_url: string;
  ollama_model: string;
  ollama_embedding_model: string;
}
