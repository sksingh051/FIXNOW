export type DeviceType = "split_ac" | "washing_machine";
export type WarrantyStatus = "active" | "expiring_soon" | "expired" | "unknown";
export type SafetyLevel = "safe" | "careful" | "technician";
export type ConfidenceLevel = "exact" | "similar" | "generic";

export interface MaintenanceReminder {
  title: string;
  interval_days: number;
  next_due_date: string;
  due_soon: boolean;
}

export interface Device {
  id: string;
  nickname: string;
  device_type: DeviceType;
  brand: string;
  model: string;
  series: string;
  manual_id: string | null;
  manual_status: string | null;
  manual_filename: string | null;
  manual_page_count: number | null;
  manual_ocr_used: boolean;
  manual_error_message: string | null;
  purchase_date: string | null;
  warranty_months: number | null;
  warranty_expiry: string | null;
  warranty_status: WarrantyStatus;
  notes: string | null;
  created_at: string;
  maintenance_reminders: MaintenanceReminder[];
}

export interface DeviceCreateInput {
  nickname: string;
  device_type: DeviceType;
  brand: string;
  model: string;
  series: string;
  manual_id?: string | null;
  purchase_date?: string | null;
  warranty_months?: number | null;
  notes?: string | null;
}

export interface CatalogModel {
  manual_id: string;
  brand: string;
  model: string;
  series: string;
  device_type: DeviceType;
  source: string;
  page_count: number;
}

export interface ManualStatusItem {
  manual_id: string;
  status: string;
  original_filename: string;
  brand: string;
  model: string;
  series: string;
  device_type: DeviceType;
  page_count: number;
  chunk_count: number;
  ocr_used: boolean;
  error_message: string | null;
  source: string;
  source_url: string | null;
  uploaded_at: string;
  ingested_at: string | null;
}

export interface DetectedManualMetadata {
  brand: string;
  model: string;
  series: string;
  device_type: DeviceType | null;
}

export interface ManualUploadResponse {
  manual_id: string;
  status: string;
  original_filename: string;
  page_count: number;
  detected_metadata: DetectedManualMetadata;
  duplicate: boolean;
  message: string | null;
  existing_model_manual_id: string | null;
  device_type_mismatch_warning: string | null;
}

export interface SymptomExtraction {
  device_type: string;
  symptoms: string[];
  error_code: string | null;
  onset: string | null;
  already_tried: string[];
  normalized_query: string;
  missing_info: string[];
  clarifying_question: string | null;
}

export interface RepairStep {
  text: string;
  safety: SafetyLevel;
}

export interface Citation {
  page: number;
  section: string;
  source_file: string;
  manual_id?: string | null;
  source_url?: string | null;
}

export interface DiagnosisAnswer {
  likely_causes: string[];
  steps: RepairStep[];
  summary: string;
  needs_technician: boolean;
  citations: Citation[];
  warranty_warning: string | null;
  disclaimer: string;
}

export interface RetrievedChunk {
  chunk_id: string;
  manual_id: string;
  brand: string;
  model: string;
  series: string;
  device_type: string;
  section_type: string;
  page_no: number;
  safety_level: string;
  source_file: string;
  heading: string;
  text: string;
  bm25_score: number;
  dense_score: number;
  rrf_score: number;
  rerank_score: number;
}

export interface DiagnoseResponse {
  type: "clarification" | "answer";
  conversation_id: string;
  question: string | null;
  diagnosis_id: string | null;
  symptoms: SymptomExtraction | null;
  confidence_level: ConfidenceLevel | null;
  resolution_note: string | null;
  answer: DiagnosisAnswer | null;
  upload_prompt: boolean;
  retrieved_chunks: RetrievedChunk[];
}

export interface DeviceHistoryItem {
  diagnosis_id: string;
  user_text: string;
  confidence_level: ConfidenceLevel;
  extracted_symptoms: SymptomExtraction;
  answer: DiagnosisAnswer;
  created_at: string;
  resolved: boolean | null;
  comment: string | null;
}

export interface EvalModeMetrics {
  queries_evaluated: number;
  recall_at_1: number;
  recall_at_3: number;
  recall_at_5: number;
  mrr: number;
}

export interface EvalResultsResponse {
  eval: {
    generated_at: string | null;
    total_queries: number;
    modes: Record<string, EvalModeMetrics>;
  };
  feedback_stats: {
    total_diagnoses: number;
    total_feedback: number;
    resolved_count: number;
    fix_success_rate: number | null;
  };
}

export interface HealthResponse {
  status: string;
  app: string;
  database: string;
  llm_provider: string;
  library_mode: string;
}
