export type LogicalType =
  | "integer"
  | "float"
  | "decimal"
  | "boolean"
  | "string"
  | "date"
  | "timestamp"
  | "unknown";

export interface ColumnMeta {
  name: string;
  logical_type: LogicalType;
}

export interface IngestionChange {
  kind: string;
  column: string;
  message: string;
}

export interface ColumnProfile {
  name: string;
  logical_type: LogicalType;
  null_count: number;
  null_rate: number;
  distinct_count: number;
  cardinality_ratio: number;
  min: number | string | null;
  max: number | string | null;
  mean: number | null;
  sample_values: unknown[];
  is_pii?: boolean;
}

export interface DatasetProfile {
  row_count: number;
  column_count: number;
  duplicate_rows: number;
  date_coverage: Record<string, { min: string | null; max: string | null }>;
  pii_columns: string[];
  quality_issues: string[];
  columns: ColumnProfile[];
  preview_rows: Record<string, unknown>[];
}

export interface KnowledgeColumn {
  name: string;
  meaning: string;
  analysis_role?: "outcome" | "factor" | "date" | "id" | "ignore";
  aggregation?: "sum" | "average" | "none";
  direction?: "higher_is_better" | "lower_is_better" | "neutral" | null;
  role: string;
  date_kind?: "event_date" | "attribute_date" | null;
  unit: string | null;
  summable: boolean;
  confidence: number;
  needs_confirmation?: boolean;
}

export interface DatasetKnowledge {
  row_grain?: string;
  subject_area?: string;
  summary?: string;
  primary_outcome?: string | null;
  primary_outcome_reason?: string;
  columns?: KnowledgeColumn[];
  important_metrics?: string[];
  candidate_dimensions?: string[];
  overall_confidence?: number;
  ai_generated?: boolean;
  verified_formulas?: { name: string; left: string; op: string; right: string; description?: string }[];
  discarded_formulas?: { name: string; reason: string }[];
}

export interface WorkingInfo {
  steps: string[];
  filters: string[];
  rows_scanned: number;
  rows_returned: number;
  warnings: string[];
  reliability_flags: string[];
  engine: string;
  duration_ms: number;
  plan_id: string;
  result_ids: string[];
}

export interface EvidenceItem {
  result_id: string;
  field: string;
  value: unknown;
  note?: string;
}

export interface AnalysisCardData {
  card_id: string;
  kind: "discovery" | "question_answer";
  title: string;
  question?: string | null;
  narrative: string;
  key_finding: string;
  evidence: EvidenceItem[];
  recommendation?: string | null;
  confidence: string;
  assumptions: string[];
  follow_up_questions: string[];
  result_ids: string[];
  chart_spec: Record<string, unknown> | null;
  table: {
    columns: ColumnMeta[];
    rows: Record<string, unknown>[];
    row_count: number;
  };
  warnings: { code: string; message: string; column?: string | null }[];
  reliability_flags: string[];
  score?: number;
  working: WorkingInfo;
}

export interface TimelineEvent {
  event_id: string;
  session_id: string;
  event_type: string;
  title: string;
  summary: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface SessionSummary {
  session_id: string;
  dataset_id: string;
  dataset_version_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface DatasetSummary {
  dataset_id: string;
  name: string;
  original_filename: string;
  file_format: string;
  active_version_id: string;
  latest_session_id?: string | null;
  row_count: number;
  column_count: number;
  created_at: string;
}
