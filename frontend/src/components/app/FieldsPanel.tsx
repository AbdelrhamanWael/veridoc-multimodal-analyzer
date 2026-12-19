import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Check, ChevronDown, FileText, Pencil, Plus, RotateCcw, ScanLine, TriangleAlert, X } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { EmptyState, ErrorState, TypeBadge } from '@/components/app/common'
import { useFields, qk } from '@/hooks/queries'
import { api } from '@/lib/api'
import { CONFIDENCE_META, methodLabel, percent, TYPE_META } from '@/lib/format'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/store/ui'
import type { DocDetail, Field, PageBox } from '@/types/api'

const schema = z.object({ value: z.string().max(2000, 'Keep it under 2000 characters') })
type FormValues = z.infer<typeof schema>

function fieldBoxes(f: Field): PageBox[] {
  return (f.boxes ?? []).filter((b) => typeof b.x0 === 'number')
}

function EditForm({ field, docId, onDone }: { field: Field; docId: string; onDone: () => void }) {
  const qc = useQueryClient()
  const { register, handleSubmit, formState: { errors, isDirty } } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { value: field.value ?? '' } })
  const save = useMutation({
    mutationFn: (v: string) => api.fields.update(docId, field.id, v.trim() === '' ? null : v.trim()),
    onSuccess: (f) => {
      qc.setQueryData<Field[]>(qk.fields(docId), (old) => old?.map((x) => (x.id === f.id ? f : x)))
      void qc.invalidateQueries({ queryKey: qk.suggestions(docId) })
      toast.success(`${field.label} updated`)
      onDone()
    },
    onError: (e: Error) => toast.error('Could not save', { description: e.message }),
  })
  return (
    <form onSubmit={handleSubmit((v) => save.mutate(v.value))} className="mt-2 space-y-1.5" onClick={(e) => e.stopPropagation()}>
      <div className="flex items-center gap-1.5">
        <Input autoFocus aria-label={`Edit ${field.label}`} className="h-8 text-sm" {...register('value')} onKeyDown={(e) => e.key === 'Escape' && onDone()} />
        <Button type="submit" size="icon-sm" aria-label="Save" disabled={!isDirty || save.isPending}><Check /></Button>
        <Button type="button" size="icon-sm" variant="ghost" aria-label="Cancel" onClick={onDone}><X /></Button>
      </div>
      {errors.value && <p className="text-xs text-destructive">{errors.value.message}</p>}
    </form>
  )
}

/** What each document type covers, in plain words (an invoice also covers bills and purchase orders). */
const TYPE_HINT: Record<string, string> = {
  invoice: 'Invoices, bills and purchase orders',
  form: 'Application and registration forms',
  university_document: 'Letters and records issued by a university',
  academic_transcript: 'Course lists with grades and GPA',
  certificate: 'Certificates of completion or achievement',
  business_document: 'Agreements, contracts, memos and reports',
  other: 'Not recognised as one of the supported types',
}

function SectionHeader({ title, meta, children }: { title: string; meta?: string; children?: React.ReactNode }) {
  return (
    <div className="mb-2 flex items-baseline justify-between gap-3">
      <h2 className="text-[13px] font-semibold tracking-tight">{title}</h2>
      {meta && <span className="t-meta t-num">{meta}</span>}
      {children}
    </div>
  )
}

/** Confidence as a dot, a word and a number (never colour alone). It is a heuristic and says so. */
function ConfidenceMark({ field }: { field: Field }) {
  if (field.is_edited) return <span className="t-meta">Corrected by you</span>
  const m = CONFIDENCE_META[field.confidence_level]
  const low = field.confidence_level === 'low' || field.state === 'low_quality'
  const ambiguous = field.state === 'ambiguous'
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span className={cn('inline-flex cursor-help items-center gap-1.5 text-[11px]', low ? 'font-medium text-[var(--status-warning-text,var(--foreground))]' : 'text-muted-foreground')}>
          {low ? <TriangleAlert className="size-3 text-[var(--status-warning)]" /> : <span className={cn('size-1.5 rounded-full', m.dot)} />}
          <span>{ambiguous ? 'Several candidates' : low ? 'Check this value' : m.label}</span>
          {field.confidence !== null && <span className="t-num">{Math.round(field.confidence * 100)}%</span>}
          {field.ocr_quality !== null && field.ocr_quality !== undefined && field.ocr_quality < 1 && <span className="t-meta">OCR {Math.round(field.ocr_quality * 100)}%</span>}
        </span>
      </TooltipTrigger>
      <TooltipContent className="max-w-[260px]">A heuristic score: how reliable the matching strategy is, scaled by OCR quality. It is not a calibrated probability, and a wrong value can still score high. OCR is the recognition quality of the supporting words only.{ambiguous && field.alternatives?.length ? ` Other candidates in the document: ${field.alternatives.join('; ')}.` : ''}</TooltipContent>
    </Tooltip>
  )
}

function FieldRow({ field, docId, pages }: { field: Field; docId: string; pages: number }) {
  const { highlight, jumpTo, setHighlight } = useWorkspace()
  const qc = useQueryClient()
  const [editing, setEditing] = useState(false)
  const [open, setOpen] = useState(false)
  const hid = `field-${field.id}`
  const active = highlight?.id === hid
  const boxes = fieldBoxes(field)
  const missing = field.value === null || field.value === ''
  const low = !missing && !field.is_edited && (field.confidence_level === 'low' || field.state === 'low_quality' || field.state === 'ambiguous')
  const revert = useMutation({
    mutationFn: () => api.fields.revert(docId, field.id),
    onSuccess: (f) => {
      qc.setQueryData<Field[]>(qk.fields(docId), (old) => old?.map((x) => (x.id === f.id ? f : x)))
      toast.success('Restored the extracted value')
    },
  })
  const select = () => {
    if (missing) return setEditing(true)
    if (active) return setHighlight(null)
    if (boxes.length) jumpTo({ id: hid, label: field.label, boxes, tone: 'field' })
    setOpen(true)
  }

  return (
    <li className={cn('group relative px-3.5 py-2.5 transition-colors', active && 'bg-accent/50', low && 'bg-[color-mix(in_oklch,var(--status-warning)_7%,transparent)]')} data-testid="field-row" data-field={field.name}>
      {low && <span aria-hidden className="absolute inset-y-0 left-0 w-[3px] bg-[var(--status-warning)]" />}
      <div className="grid grid-cols-[5.75rem_minmax(0,1fr)_auto] items-start gap-x-2.5">
        <span className="t-label pt-[3px] leading-snug text-muted-foreground">{field.label}</span>
        <button type="button" onClick={select} className="min-w-0 text-left outline-none focus-visible:rounded focus-visible:ring-2 focus-visible:ring-ring/60"
          aria-label={missing ? `${field.label}: not found. Add a value` : `${field.label}: ${field.value}. Show in document`}>
          {missing
            ? <span className="block text-sm italic text-muted-foreground" data-testid="field-value">Not found</span>
            : <span className="block break-words text-sm font-medium leading-snug" data-testid="field-value">{field.value}</span>}
          {!missing && (
            <span className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-0.5">
              <ConfidenceMark field={field} />
              {pages > 1 && field.source_page && <span className="t-meta">Page {field.source_page}</span>}
              {field.is_edited && <span className="rounded-full bg-accent px-1.5 py-px text-[10px] font-medium text-accent-foreground">Edited</span>}
            </span>
          )}
        </button>
        <div className="flex shrink-0 items-center gap-0.5">
          <Button variant="ghost" size="icon-xs" aria-label={missing ? `Add ${field.label}` : `Edit ${field.label}`} className={cn(!missing && 'opacity-50 group-hover:opacity-100')} onClick={() => setEditing(true)}>{missing ? <Plus /> : <Pencil />}</Button>
          {!missing && <Button variant="ghost" size="icon-xs" aria-label="Details" aria-expanded={open} onClick={() => setOpen(!open)}><ChevronDown className={cn('transition-transform', open && 'rotate-180')} /></Button>}
        </div>
      </div>
      {editing && <div className="pl-[6.5rem]"><EditForm field={field} docId={docId} onDone={() => setEditing(false)} /></div>}
      <AnimatePresence initial={false}>
        {open && !missing && (
          <motion.dl initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden text-xs">
            <div className="mt-2.5 space-y-2 border-t pt-2.5 pl-[6.5rem]">
              {field.supporting_text && <div><dt className="t-label mb-1 text-muted-foreground">Found in</dt><dd className="rounded-md bg-muted px-2.5 py-1.5 leading-relaxed">{field.supporting_text}</dd></div>}
              <div className="flex justify-between gap-3"><dt className="text-muted-foreground">Method</dt><dd className="text-right font-medium">{methodLabel(field.extraction_method)}</dd></div>
              {field.is_edited && (
                <div className="flex items-center justify-between gap-3">
                  <dt className="text-muted-foreground">Extracted value</dt>
                  <dd className="flex items-center gap-2"><span className="font-medium">{field.original_value ?? 'none'}</span>
                    <Button size="xs" variant="outline" disabled={revert.isPending} onClick={() => revert.mutate()}><RotateCcw /> Restore</Button></dd>
                </div>
              )}
            </div>
          </motion.dl>
        )}
      </AnimatePresence>
    </li>
  )
}

/** Fields that are not in the document, in one quiet group instead of a card each. Nothing was guessed for them. */
function MissingGroup({ fields, docId, pages }: { fields: Field[]; docId: string; pages: number }) {
  const [open, setOpen] = useState(false)
  if (fields.length === 0) return null
  return (
    <div className="border-t">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="flex w-full items-start gap-2 px-3.5 py-2.5 text-left outline-none hover:bg-muted/40 focus-visible:bg-muted/40">
        <ChevronDown className={cn('mt-0.5 size-3.5 shrink-0 text-muted-foreground transition-transform', !open && '-rotate-90')} />
        <span className="min-w-0">
          <span className="block text-xs font-medium">Not found in this document <span className="t-num text-muted-foreground">({fields.length})</span></span>
          {!open && <span className="t-meta mt-0.5 block truncate">{fields.map((f) => f.label).join(', ')}</span>}
        </span>
      </button>
      {open && (
        <>
          <p className="t-meta px-3.5 pb-1.5 pl-9">These are not printed in the document, so nothing was guessed. You can add a value yourself.</p>
          <ul className="divide-y border-t bg-muted/20">{fields.map((f) => <FieldRow key={f.id} field={f} docId={docId} pages={pages} />)}</ul>
        </>
      )}
    </div>
  )
}

function Overview({ doc }: { doc: DocDetail }) {
  const shares = doc.classification_detail?.shares
  const runnerUp = shares ? Object.entries(shares).filter(([k]) => k !== doc.document_type && k !== 'other').sort((a, b) => b[1] - a[1])[0] : undefined
  const ranked = shares ? Object.entries(shares).sort((a, b) => b[1] - a[1]).slice(0, 4) : []
  const words = doc.pages.reduce((n, p) => n + p.word_count, 0)
  const source = doc.text_source === 'native' ? 'PDF text layer' : doc.text_source === 'mixed' ? 'Text layer + OCR' : 'OCR'
  const closeCall = runnerUp && runnerUp[1] >= 0.1
  return (
    <section className="surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <TypeBadge type={doc.document_type} />
        {doc.classification_confidence !== null && (
          <Tooltip>
            <TooltipTrigger asChild><span className="t-meta cursor-help underline decoration-dotted underline-offset-2">{doc.classification_detail?.status === 'uncertain' ? 'Uncertain: match ' : doc.classification_detail?.status === 'abstained' ? 'No type matched: match ' : 'Match '}{percent(doc.classification_confidence)}</span></TooltipTrigger>
            <TooltipContent className="max-w-[280px]">Relative match among the document types (softmax over rule and embedding-similarity scores). It is not a calibrated probability.</TooltipContent>
          </Tooltip>
        )}
      </div>
      <p className="t-meta mt-1.5">{TYPE_HINT[doc.document_type ?? 'other'] ?? ''}</p>
      {closeCall && runnerUp && (
        <p className="mt-2 flex items-start gap-1.5 rounded-md bg-muted/60 px-2.5 py-1.5 text-xs text-muted-foreground">
          <TriangleAlert className="mt-px size-3.5 shrink-0 text-[var(--status-warning)]" />
          <span>Also resembles <b className="font-medium text-foreground">{TYPE_META[runnerUp[0]]?.label ?? runnerUp[0]}</b> ({percent(runnerUp[1])}). If the type looks wrong, the fields below may not fit.</span>
        </p>
      )}
      {doc.summary && (
        <div className="mt-3.5">
          <p className="t-label mb-1 text-muted-foreground">Summary</p>
          <p className="text-sm leading-relaxed">{doc.summary}</p>
        </div>
      )}
      <p className="t-meta mt-3.5 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 border-t pt-3">
        {doc.text_source === 'native' ? <FileText className="size-3.5" /> : <ScanLine className="size-3.5" />}
        <span>{source}</span><span aria-hidden>&middot;</span>
        <span>{doc.page_count} {doc.page_count === 1 ? 'page' : 'pages'}</span><span aria-hidden>&middot;</span>
        <span>{words.toLocaleString()} words</span>
        {doc.ocr_confidence !== null && <><span aria-hidden>&middot;</span><span>OCR confidence {Math.round(doc.ocr_confidence)}%</span></>}
      </p>
      {ranked.length > 0 && (
        <details className="group/d mt-2.5 text-xs">
          <summary className="cursor-pointer select-none list-none text-muted-foreground underline decoration-dotted underline-offset-2 hover:text-foreground [&::-webkit-details-marker]:hidden">How was this decided?</summary>
          <ul className="mt-2 space-y-1.5" aria-label="Match share by document type">
            {ranked.map(([k, v]) => (
              <li key={k} className="grid grid-cols-[8.5rem_1fr_2.5rem] items-center gap-2">
                <span className={cn('truncate', k === doc.document_type ? 'font-medium' : 'text-muted-foreground')}>{TYPE_META[k]?.label ?? k}</span>
                <span className="h-1.5 overflow-hidden rounded-full bg-muted"><span className="block h-full rounded-full bg-[var(--chart-1)]" style={{ width: `${Math.max(2, v * 100)}%` }} /></span>
                <span className="t-num text-right text-muted-foreground">{percent(v)}</span>
              </li>
            ))}
          </ul>
          <p className="t-meta mt-2 leading-relaxed">Keyword rules and text similarity to a short description of each type. Not a trained model, and the shares are relative, not probabilities.</p>
        </details>
      )}
    </section>
  )
}

function EntityRow({ field }: { field: Field }) {
  const { jumpTo, highlight } = useWorkspace()
  const [all, setAll] = useState(false)
  const items = field.items?.length ? field.items : [{ value: field.value ?? '' }]
  const shown = all ? items : items.slice(0, 6)
  return (
    <li className="grid grid-cols-[5.75rem_minmax(0,1fr)] gap-x-2.5 px-3.5 py-2.5">
      <span className="t-label pt-1 leading-snug text-muted-foreground">{field.label}</span>
      <div className="flex flex-wrap items-center gap-1.5">
        {shown.map((it, i) => {
          const text = String(it.value ?? it.title ?? '')
          const bx = ((it.boxes as PageBox[] | undefined) ?? []).filter((b) => typeof b.x0 === 'number')
          const id = `${field.id}-${i}`
          return (
            <button key={i} type="button" disabled={bx.length === 0} aria-label={bx.length ? `${text}. Show in document` : text}
              onClick={() => bx.length && jumpTo({ id, label: text, boxes: bx, tone: 'field' })}
              className={cn('max-w-full truncate rounded-md bg-muted px-2 py-0.5 text-xs transition-colors enabled:hover:bg-accent enabled:hover:text-accent-foreground', highlight?.id === id && 'bg-accent text-accent-foreground')}>{text}</button>
          )
        })}
        {items.length > 6 && (
          <button type="button" onClick={() => setAll(!all)} className="rounded-md px-1.5 py-0.5 text-xs text-primary hover:underline">{all ? 'Show less' : `+${items.length - 6} more`}</button>
        )}
      </div>
    </li>
  )
}

function TableField({ field }: { field: Field }) {
  const { jumpTo, highlight } = useWorkspace()
  const items = field.items ?? []
  // group the rows under their term: "Fall 2023 - 4 courses - 13 credits" reads better than a Term column that wraps
  const groups = new Map<string, { it: (typeof items)[number]; i: number }[]>()
  items.forEach((it, i) => {
    const k = String(it.term ?? 'Other')
    groups.set(k, [...(groups.get(k) ?? []), { it, i }])
  })
  return (
    <div className="overflow-hidden rounded-xl border bg-card">
      <div className="grid grid-cols-[minmax(0,1fr)_2rem_2.5rem] gap-x-2 border-b bg-muted/40 px-3.5 py-1.5">
        {['Course', 'Cr.', 'Grade'].map((h, i) => <span key={h} className={cn('t-label text-muted-foreground', i > 0 && 'text-right')}>{h}</span>)}
      </div>
      {[...groups].map(([term, rows]) => {
        const credits = rows.reduce((n, { it }) => n + (Number(it.credits) || 0), 0)
        return (
          <section key={term} className="border-b last:border-0" aria-label={term}>
            <div className="flex items-baseline justify-between gap-2 bg-muted/20 px-3.5 py-1.5">
              <h3 className="text-xs font-semibold">{term}</h3>
              <span className="t-meta t-num">{rows.length} {rows.length === 1 ? 'course' : 'courses'}{credits > 0 ? ` \u00b7 ${credits} credits` : ''}</span>
            </div>
            <ul className="divide-y">
              {rows.map(({ it, i }) => {
                const id = `course-${i}`
                const b = it.box as number[] | undefined
                const box: PageBox[] = b ? [{ page: it.page ?? 1, x0: b[0], y0: b[1], x1: b[2], y1: b[3] }] : []
                return (
                  <li key={i}>
                    <button type="button" onClick={() => box.length && jumpTo({ id, label: it.title ?? 'Course', boxes: box, tone: 'field' })}
                      className={cn('grid w-full grid-cols-[minmax(0,1fr)_2rem_2.5rem] items-baseline gap-x-2 px-3.5 py-2 text-left text-sm outline-none hover:bg-muted/40 focus-visible:bg-muted/40', highlight?.id === id && 'bg-accent')}>
                      <span className="min-w-0"><span className="block font-medium leading-snug">{it.title}</span>{it.code && <span className="t-meta t-num">{it.code}</span>}</span>
                      <span className="t-num text-right">{it.credits}</span>
                      <span className="text-right font-medium">{it.grade}</span>
                    </button>
                  </li>
                )
              })}
            </ul>
          </section>
        )
      })}
    </div>
  )
}

export function FieldsPanel({ doc }: { doc: DocDetail }) {
  const { data, isLoading, isError, error, refetch } = useFields(doc.id)
  const core = (data ?? []).filter((f) => f.group === 'core')
  const tables = (data ?? []).filter((f) => f.group === 'table' && f.items?.length)
  const entities = (data ?? []).filter((f) => f.group !== 'core' && f.group !== 'table' && (f.value || f.items?.length))
  const present = core.filter((f) => f.value)
  const missing = core.filter((f) => !f.value)
  const toCheck = present.filter((f) => !f.is_edited && f.confidence_level === 'low').length

  return (
    <div className="space-y-5 p-4">
      <Overview doc={doc} />

      <section>
        <SectionHeader title="Key details" meta={data ? `${present.length} of ${core.length} found${toCheck ? ` \u00b7 ${toCheck} to check` : ''}` : undefined} />
        {isLoading && <div className="space-y-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-12" />)}</div>}
        {isError && <ErrorState message={error.message} onRetry={() => void refetch()} />}
        {data && core.length === 0 && <EmptyState title="No fields for this document type" description="The document was classified as Other, so only entities and a summary are available." />}
        {core.length > 0 && (
          <div className="overflow-hidden rounded-xl border bg-card">
            {present.length > 0
              ? <ul className="divide-y">{present.map((f) => <FieldRow key={f.id} field={f} docId={doc.id} pages={doc.page_count} />)}</ul>
              : <p className="px-3.5 py-3 text-sm text-muted-foreground">No fields from this type were found in the document.</p>}
            <MissingGroup fields={missing} docId={doc.id} pages={doc.page_count} />
          </div>
        )}
      </section>

      {tables.map((t) => (
        <section key={t.id}>
          <SectionHeader title={t.label} meta={`${t.items?.length} rows`} />
          <TableField field={t} />
        </section>
      ))}

      {entities.length > 0 && (
        <section>
          <SectionHeader title="Also detected" meta="Click an item to find it in the document" />
          <ul className="divide-y overflow-hidden rounded-xl border bg-card">{entities.map((f) => <EntityRow key={f.id} field={f} />)}</ul>
        </section>
      )}
    </div>
  )
}
