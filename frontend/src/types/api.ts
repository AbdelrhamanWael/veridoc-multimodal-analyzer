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
  /** confident | uncertain (weak or close call) | abstained (no type convincing). Heuristic thresholds. */
  status?: 'confident' | 'uncertain' | 'abstained'
  margin?: number | null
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

export type FieldState = 'extracted' | 'low_quality' | 'ambiguous' | 'missing' | 'corrected'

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
  /** always 'heuristic': strategy weight x OCR quality, not a calibrated probability */
  confidence_kind: 'heuristic'
  /** mean OCR word confidence (0..1) of the supporting words; kept apart from `confidence` */
  ocr_quality: number | null
  state: FieldState
  /** other candidate values when state is 'ambiguous' */
  alternatives: string[] | null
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
  field_label?: string | null
  /** the summary claim this evidence supports */
  claim?: string | null
  /** field evidence: the value shown is a user correction; `original_value` is what the document says */
  corrected?: boolean
  original_value?: string | null
  ocr_quality?: number | null
  extraction_method?: string | null
}

export interface AnswerMeta {
  answerable: boolean
  method: string
  kind: string
  score: number | null
  retrieval_score: number | null
  reason: string | null
  elapsed_ms: number
  abstain_code?: string | null
  uses_correction?: boolean
  clarification?: string[] | null
  needs_clarification?: boolean
  /** 'model_span_score': the QA model's own score, not a probability that the answer is right */
  score_kind?: string | null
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
  /** size of the ORIGINAL uploaded files (alias of upload_bytes) */
  storage_bytes: number
  upload_bytes: number
}

export interface AnalyticsRange {
  days: number
  start: string
  end: string
  basis: 'uploaded_at'
}

export interface EvalSummary {
  kind: string
  generated: string | null
  qa?: Record<string, number | null> | null
  extraction?: Record<string, unknown> | null
  classification?: Record<string, unknown> | null
  documents?: number | null
}

/** Every chart except `lifetime` follows `range` (documents by upload time, questions by the time asked). */
export interface Analytics {
  range: AnalyticsRange
  definitions: Record<string, string>
  totals: Overview
  lifetime: Overview
  uploads_over_time: { date: string; uploads: number }[]
  type_distribution: { type: string; count: number }[]
  processed_by_category: { type: string; processed: number; total: number }[]
  success_vs_failure: { name: string; value: number }[]
  stage_durations: { stage: string; avg_ms: number }[]
  ocr_confidence_distribution: { range: string; documents: number }[]
  processing_time_distribution: { range: string; documents: number }[]
  processing_time_range_ms: { min: number | null; max: number | null }
  processing_performance: { name: string; seconds: number; source: string }[]
  failures_by_stage: { stage: string; count: number }[]
  extraction_by_type: { type: string; documents: number; fields: number; found: number; coverage: number | null; low_quality: number; ambiguous: number; corrected: number }[]
  field_states: { state: string; count: number }[]
  field_confidence: { level: string; count: number }[]
  page_sources: { name: string; value: number }[]
  assistant: {
    questions: number
    answered: number
    abstained: number
    clarifications: number
    uses_correction: number
    by_method: { method: string; count: number }[]
    by_abstain_code: { code: string; count: number }[]
  }
  evaluation: { available: boolean; regression?: EvalSummary; independent?: EvalSummary }
}

export interface ApiErrorBody {
  error?: { code?: string; message?: string }
  detail?: unknown
}

export type LayoutLMv3Label = 'HEADER' | 'QUESTION' | 'ANSWER'

export interface LayoutLMv3Entity {
  text: string
  label: LayoutLMv3Label
  score: number
  page: number
  bbox: PageBox
}

export interface LayoutLMv3Pair {
  question: string
  answer: string
  question_score: number
  answer_score: number
  page: number
  question_bbox: PageBox
  answer_bbox: PageBox
  relation: 'right' | 'below'
}

export interface LayoutLMv3TableCell {
  text: string
  score: number
  bbox: PageBox
}

export interface LayoutLMv3TableRow {
  cells: Record<string, LayoutLMv3TableCell | null>
}

export interface LayoutLMv3Table {
  page: number
  headers: LayoutLMv3TableCell[]
  rows: LayoutLMv3TableRow[]
}

export interface LayoutLMv3Result {
  status: 'ok' | 'model_not_ready'
  document_id: string
  model_dir: string
  notebook_path: string
  entities: LayoutLMv3Entity[]
  headers?: LayoutLMv3Entity[]
  pairs?: LayoutLMv3Pair[]
  tables?: LayoutLMv3Table[]
  unpaired?: LayoutLMv3Entity[]
  counts: Record<LayoutLMv3Label, number>
  latency_ms: number
  message: string | null
}

export interface LayoutLMv3Metrics {
  model_name?: string
  dataset?: string
  before?: Record<string, number>
  after?: Record<string, number>
}

export interface LayoutLMv3Status {
  ready: boolean
  loaded: boolean
  model_dir: string
  notebook_path: string
  metrics: LayoutLMv3Metrics | null
  error: string | null
}

export interface YoloDetection {
  label: string
  confidence: number
  page: number
  bbox: PageBox
}

export interface YoloResult {
  status: 'ok' | 'model_not_ready'
  document_id: string
  model_path: string
  notebook_path: string
  ultralytics_installed: boolean
  detections: YoloDetection[]
  counts: Record<string, number>
  latency_ms: number
  conf: number
  iou: number
  message: string | null
}

export interface YoloStatus {
  ready: boolean
  weights_found: boolean
  ultralytics_installed: boolean
  loaded: boolean
  model_path: string
  notebook_path: string
  metrics: Record<string, unknown> | null
  error: string | null
}

export interface HsvBox {
  color: 'blue' | 'red' | 'yellow' | string
  page: number
  bbox: PageBox
}

export interface OverlapWarning {
  page: number
  source: string
  visual_label: string
  text_label: string
  text: string
  iou: number
  visual_bbox: PageBox
  text_bbox: PageBox
  message: string
}

export interface CombinedResult {
  document_id: string
  latency_ms: number
  layoutlmv3: LayoutLMv3Result
  yolo: YoloResult
  hsv: {
    applied: boolean
    max_coverage_ratio: number
    counts: Record<string, number>
    boxes: HsvBox[]
  }
  overlap_warnings: OverlapWarning[]
}
