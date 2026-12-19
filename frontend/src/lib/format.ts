import type { ConfidenceLevel, DocType } from '@/types/api'

export function formatBytes(n: number | null | undefined): string {
  if (n === null || n === undefined) return '-'
  if (n < 1024) return `${n} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let v = n / 1024
  let i = 0
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024
    i++
  }
  return `${v >= 100 ? v.toFixed(0) : v.toFixed(1)} ${units[i]}`
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return '-'
  if (ms < 1000) return `${Math.round(ms)} ms`
  const s = ms / 1000
  if (s < 60) return `${s.toFixed(s < 10 ? 1 : 0)} s`
  return `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`
}

/** The backend stores naive UTC timestamps; treat them as UTC. */
export function parseDate(s: string): Date {
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : s + 'Z')
}

export function formatDate(s: string | null | undefined): string {
  if (!s) return '-'
  return parseDate(s).toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

export function relativeTime(s: string | null | undefined): string {
  if (!s) return '-'
  const diff = (Date.now() - parseDate(s).getTime()) / 1000
  if (diff < 45) return 'just now'
  if (diff < 3600) return `${Math.round(diff / 60)} min ago`
  if (diff < 86400) return `${Math.round(diff / 3600)} h ago`
  if (diff < 7 * 86400) return `${Math.round(diff / 86400)} d ago`
  return parseDate(s).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
}

export function dayGroup(s: string): 'Today' | 'Yesterday' | 'This week' | 'Earlier' {
  const d = parseDate(s)
  const start = new Date()
  start.setHours(0, 0, 0, 0)
  const days = Math.floor((start.getTime() - new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()) / 86400000)
  if (days <= 0) return 'Today'
  if (days === 1) return 'Yesterday'
  if (days < 7) return 'This week'
  return 'Earlier'
}

export const percent = (v: number | null | undefined, digits = 0) => (v === null || v === undefined ? '-' : `${(v * 100).toFixed(digits)}%`)

export const TYPE_META: Record<string, { label: string; color: string; short: string }> = {
  invoice: { label: 'Invoice', color: 'var(--t-invoice)', short: 'INV' },
  form: { label: 'Form', color: 'var(--t-form)', short: 'FRM' },
  university_document: { label: 'University document', color: 'var(--t-university)', short: 'UNI' },
  academic_transcript: { label: 'Academic transcript', color: 'var(--t-transcript)', short: 'TRN' },
  certificate: { label: 'Certificate', color: 'var(--t-certificate)', short: 'CRT' },
  business_document: { label: 'Business document', color: 'var(--t-business)', short: 'BUS' },
  other: { label: 'Other', color: 'var(--t-other)', short: 'OTH' },
}
export const DOC_TYPES = Object.keys(TYPE_META) as DocType[]
export const typeMeta = (t: string | null | undefined) => TYPE_META[t ?? 'other'] ?? TYPE_META.other

export const CONFIDENCE_META: Record<ConfidenceLevel, { label: string; cls: string; dot: string }> = {
  high: { label: 'High', cls: 'bg-success-soft text-success', dot: 'bg-success' },
  medium: { label: 'Medium', cls: 'bg-warning-soft text-[color-mix(in_oklch,var(--warning),var(--foreground)_30%)]', dot: 'bg-warning' },
  low: { label: 'Low', cls: 'bg-danger-soft text-destructive', dot: 'bg-destructive' },
  none: { label: 'Not found', cls: 'bg-muted text-muted-foreground', dot: 'bg-muted-foreground/40' },
}

export const METHOD_LABEL: Record<string, string> = {
  'label-right': 'Label, value to the right',
  'label-same': 'Label and value in one cell',
  'label-below': 'Label, value below',
  phrase: 'Phrase pattern',
  header: 'Document header',
  'table-rows': 'Table rows',
  regex: 'Pattern match',
  'qa-fallback': 'Transformer QA fallback',
  'layout-prominent': 'Most prominent text',
  'not-found': 'Not found',
  entity: 'Entity pattern',
}
export const methodLabel = (m: string | null | undefined) => (m ? METHOD_LABEL[m] ?? m.replace(/[-_]/g, ' ') : '-')

export const ANSWER_METHOD_LABEL: Record<string, string> = {
  'extracted-field': 'Extracted field',
  summary: 'Document summary',
  list: 'Extracted list',
  'extractive-qa': 'Transformer QA',
  'transformer-qa': 'Transformer QA',
  clarification: 'Needs clarification',
  abstain: 'No answer',
}

/** Plain-language reason the assistant declined (meta.abstain_code). */
export const ABSTAIN_LABEL: Record<string, string> = {
  no_document: 'No processed document',
  no_related_passage: 'Nothing related in the document',
  low_model_score: 'Model not sure enough',
  type_mismatch: 'No passage of the asked kind',
  unsupported_terms: 'Passage does not support it',
  low_ocr_quality: 'Page read too poorly',
  conflicting_evidence: 'Passages disagree',
  needs_clarification: 'Question is ambiguous',
}
export const answerMethodLabel = (m: string) => ANSWER_METHOD_LABEL[m] ?? m.replace(/[-_]/g, ' ')

export const STAGE_LABEL: Record<string, string> = {
  queued: 'Queued',
  preprocessing: 'Preprocessing',
  ocr: 'Text recognition',
  classification: 'Classification',
  extraction: 'Extraction',
  indexing: 'Indexing',
  done: 'Completed',
}

export function initials(name: string): string {
  const p = name.trim().split(/\s+/).filter(Boolean)
  if (!p.length) return '?'
  return (p[0][0] + (p.length > 1 ? p[p.length - 1][0] : '')).toUpperCase()
}
