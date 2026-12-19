/* Mirrors backend/app/schemas/api.py and the stats / system routes. Keep in sync by hand. */

export type Status = 'uploaded' | 'processing' | 'completed' | 'failed'
export type StageKey = 'preprocessing' | 'ocr' | 'classification' | 'extraction' | 'indexing'
export type DocType =
  | 'invoice'
  | 'form'
  | 'university_document'
  | 'academic_transcript'
  | 'certificate'
  | 'business_document'
  | 'other'
export type ConfidenceLevel = 'high' | 'medium' | 'low' | 'none'

/** Normalised page box (0..1) in the ORIGINAL page frame, as served for fields and evidence. */
export interface PageBox {
  page: number
  x0: number
  y0: number
  x1: number
  y1: number
}

export interface Doc {
  id: string
  original_filename: string
  mime_type: string
  file_size: number
  page_count: number
  document_type: DocType | null
  classification_confidence: number | null
  status: Status
  processing_stage: string
  error_message: string | null
  summary: string | null
  keywords: string[] | null
  text_source: 'native' | 'ocr' | 'mixed' | null
  ocr_confidence: number | null
  uploaded_at: string
  processed_at: string | null
  processing_ms: number | null
  attempts: number
  thumbnail_url: string | null
  field_count: number
}

export interface PageSummary {
  page_number: number
  width: number
  height: number
  source: 'native' | 'ocr' | string
  ocr_confidence: number | null
  word_count: number
  page_metadata: { steps?: string[]; [k: string]: unknown } | null
  has_processed_image: boolean
}

export interface ClassificationDetail {
  method?: string
  scores?: Record<string, number>
  rule_scores?: Record<string, number>
  embedding_scores?: Record<string, number>
  evidence?: string[]
  /** each type's share of the match (softmax over the blended scores): a relative score, not a probability */
  shares?: Record<string, number>
  [k: string]: unknown
}

export interface DocDetail extends Doc {
  classification_detail: ClassificationDetail | null
  stage_timings: Record<string, number> | null
  pages: PageSummary[]
}

export interface DocList {
  items: Doc[]
  total: number
  page: number
  page_size: number
}

export interface StageInfo {
  key: StageKey | string
  label: string
  state: 'pending' | 'active' | 'done' | 'skipped' | 'failed'
  duration_ms: number | null
  note: string | null
}

export interface StatusOut {
  id: string
  status: Status
  stage: string
  queued: boolean
  progress: number
  stages: StageInfo[]
  error_message: string | null
  attempts: number
}

export interface WordOut {
  text: string
  box: number[]
  conf: number
}

export interface LineOut {
  index: number
  text: string
  box: number[]
  conf: number
  words: WordOut[] | null
}

export interface PageDetail extends PageSummary {
  text: string
  lines: LineOut[]
}

export interface TableItem {
  code?: string | null
  title?: string
  credits?: string
  grade?: string
  term?: string | null
  page?: number
  box?: number[]
  value?: string
  [k: string]: unknown
}

export interface Field {
  id: number
  name: string
  label: string
  group: 'core' | 'entity' | 'table' | string
  value: string | null
  original_value: string | null
  items: TableItem[] | null
  confidence: number | null
  confidence_level: ConfidenceLevel
  source_page: number | null
  supporting_text: string | null
  extraction_method: string
  boxes: PageBox[] | null
  is_edited: boolean
  updated_at: string
}

export interface Evidence {
  document_id: string
  filename: string
  page: number
  text: string
  kind: 'field' | 'chunk' | 'summary' | string
  score: number | null
  boxes: PageBox[]
  span: [number, number] | null
  field_name: string | null
  primary: boolean
}

export interface AnswerMeta {
  answerable: boolean
  method: string
  kind: string
  score: number | null
  retrieval_score: number | null
  reason: string | null
  elapsed_ms: number
}

export interface ChatMessage {
  id: number
  document_id: string
  role: 'user' | 'assistant'
  content: string
  created_at: string
  sources: Evidence[] | null
  meta: AnswerMeta | null
}

export interface AskResponse {
  user_message: ChatMessage
  assistant_message: ChatMessage
}

export interface SettingsValues {
  display_name: string
  default_view: 'grid' | 'table'
  preprocessing: 'auto' | 'off'
  ocr_psm: 3 | 4 | 6
  qa_field_fallback: boolean
  show_ocr_boxes: boolean
  retrieval_min_similarity: number
  qa_min_score: number
}

export interface SettingsResponse {
  values: SettingsValues
  defaults: SettingsValues
}

export interface ModelStatus {
  key: 'ocr' | 'embedding' | 'qa' | string
  name: string
  task: string
  loaded: boolean
  load_seconds: number | null
  error: string | null
  device: string | null
  detail: Record<string, unknown> | null
}

export interface SystemInfo {
  app: string
  version: string
  python: string
  platform: string
  database: string
  data_dir: string
  storage: {
    uploads_bytes: number
    processed_bytes: number
    vectors_bytes: number
    database_bytes: number
    disk_free_bytes: number
    documents: number
  }
  limits: { max_upload_mb: number; max_pdf_pages: number; accepted_types: string[] }
  worker: { threads: number }
}

export interface Overview {
  total: number
  completed: number
  processing: number
  failed: number
  category_count: number
  by_category: Record<string, number>
  uploads_this_week: number
  uploads_previous_week: number
  avg_processing_ms: number | null
  success_rate: number | null
  pages_total: number
  storage_bytes: number
}

export interface Analytics {
  totals: Overview
  uploads_over_time: { date: string; uploads: number }[]
  type_distribution: { type: string; count: number }[]
  processed_by_category: { type: string; processed: number; total: number }[]
  success_vs_failure: { name: string; value: number }[]
  stage_durations: { stage: string; avg_ms: number }[]
  ocr_confidence_distribution: { range: string; documents: number }[]
  processing_performance: { name: string; seconds: number; source: string }[]
  field_confidence: { level: string; count: number }[]
  page_sources: { name: string; value: number }[]
  assistant: { answered: number; abstained: number; by_method: { method: string; count: number }[] }
}

export interface ApiErrorBody {
  error?: { code?: string; message?: string }
  detail?: unknown
}
