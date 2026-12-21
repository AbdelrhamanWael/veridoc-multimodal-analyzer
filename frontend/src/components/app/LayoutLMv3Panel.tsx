import { useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { AlertCircle, ArrowRight, ChevronDown, ChevronRight, Cpu, Loader2, Play, Sparkles, Table2 } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { qk, useExtractLayoutLMv3, useLayoutLMv3Status } from '@/hooks/queries'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/store/ui'
import type { DocDetail, LayoutLMv3Entity, LayoutLMv3Label, LayoutLMv3Pair, LayoutLMv3Result, LayoutLMv3TableCell } from '@/types/api'

const LABEL_STYLE: Record<LayoutLMv3Label, { badge: string; dot: string }> = {
  HEADER: { badge: 'border-blue-500/40 bg-blue-500/10 text-blue-700 dark:text-blue-300', dot: 'bg-blue-600' },
  QUESTION: { badge: 'border-green-600/40 bg-green-600/10 text-green-700 dark:text-green-300', dot: 'bg-green-600' },
  ANSWER: { badge: 'border-orange-500/40 bg-orange-500/10 text-orange-700 dark:text-orange-300', dot: 'bg-orange-600' },
}

export function LayoutLMv3Panel({ doc, active }: { doc: DocDetail; active: boolean }) {
  const qc = useQueryClient()
  const status = useLayoutLMv3Status()
  const extract = useExtractLayoutLMv3(doc.id)
  const cached = qc.getQueryData<LayoutLMv3Result>(qk.layoutlmv3Extract(doc.id))
  const result = extract.data ?? cached
  const { jumpTo, setLayoutlmv3Entities } = useWorkspace()
  const [unpairedOpen, setUnpairedOpen] = useState(false)

  useEffect(() => {
    if (!active) return
    if (status.data?.ready && !result && !extract.isPending) {
      extract.mutate()
    }
  }, [active, status.data?.ready, result, extract])

  useEffect(() => {
    if (active && result?.status === 'ok') {
      setLayoutlmv3Entities(result.entities)
    } else if (!active) {
      setLayoutlmv3Entities(null)
    }
  }, [active, result, setLayoutlmv3Entities])

  const metrics = status.data?.metrics
  const notReady = status.data && !status.data.ready

  const onSelectEntity = (e: LayoutLMv3Entity) => {
    jumpTo({ id: `lmv3-${e.page}-${e.text.slice(0, 10)}`, label: e.label, boxes: [e.bbox], tone: 'field' })
  }

  const onSelectPair = (p: LayoutLMv3Pair) => {
    jumpTo({
      id: `lmv3-pair-${p.page}-${p.question.slice(0, 10)}`,
      label: `${p.question} → ${p.answer}`,
      boxes: [p.question_bbox, p.answer_bbox],
      tone: 'field',
    })
  }

  const onSelectCell = (label: string, cell: LayoutLMv3TableCell) => {
    jumpTo({
      id: `lmv3-cell-${cell.bbox.page}-${cell.text.slice(0, 10)}`,
      label: `${label}: ${cell.text}`,
      boxes: [cell.bbox],
      tone: 'field',
    })
  }

  const headers = result?.headers ?? result?.entities.filter((e) => e.label === 'HEADER') ?? []
  const pairs = result?.pairs ?? []
  const tables = result?.tables ?? []
  const unpaired = result?.unpaired ?? []

  return (
    <div className="space-y-4 p-4">
      <div className="surface space-y-2.5 p-3.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold">
            <Cpu className="size-3.5 text-primary" />
            <span>Comparison Summary</span>
          </div>
          <Button size="sm" variant="outline" className="h-7 gap-1.5 px-2.5 text-xs" disabled={extract.isPending} onClick={() => extract.mutate()}>
            {extract.isPending ? <Loader2 className="size-3 animate-spin" /> : <Play className="size-3" />}
            {result ? 'Re-run' : 'Run LayoutLMv3'}
          </Button>
        </div>

        <div className="grid grid-cols-2 gap-2 text-xs">
          <div className="rounded-md border bg-muted/30 p-2">
            <p className="t-meta">Rules (Original)</p>
            <p className="t-num mt-0.5 font-semibold">{doc.field_count} fields</p>
            <p className="t-meta t-num">{doc.processing_ms ? `${doc.processing_ms} ms total` : '-'}</p>
          </div>
          <div className="rounded-md border bg-muted/30 p-2">
            <p className="t-meta">LayoutLMv3 (Multimodal)</p>
            <p className="t-num mt-0.5 font-semibold">
              {result?.status === 'ok'
                ? `${pairs.length} pairs · ${tables.length} ${tables.length === 1 ? 'table' : 'tables'}`
                : notReady
                  ? 'Weights missing'
                  : 'Not run'}
            </p>
            <p className="t-meta t-num">{result?.status === 'ok' ? `${result.latency_ms} ms CPU` : '-'}</p>
          </div>
        </div>

        {metrics?.after && (
          <div className="rounded-md border bg-muted/20 p-2 text-[11px]">
            <p className="font-medium text-foreground">FUNSD Benchmark (Before → After Fine-Tuning)</p>
            <div className="mt-1 grid grid-cols-2 gap-x-3 gap-y-0.5 text-muted-foreground">
              <span>Overall F1:</span>
              <span className="t-num font-medium text-foreground">{metrics.before?.f1?.toFixed(3) ?? '-'} → {metrics.after.f1?.toFixed(3) ?? '-'}</span>
              <span>Precision / Recall:</span>
              <span className="t-num font-medium text-foreground">{metrics.after.precision?.toFixed(3) ?? '-'} / {metrics.after.recall?.toFixed(3) ?? '-'}</span>
            </div>
          </div>
        )}
      </div>

      {(notReady || result?.status === 'model_not_ready') && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3.5 text-xs">
          <div className="flex items-start gap-2">
            <AlertCircle className="mt-0.5 size-4 shrink-0 text-amber-600 dark:text-amber-400" />
            <div className="space-y-1.5">
              <p className="font-semibold text-foreground">LayoutLMv3 fine-tuned weights not found</p>
              <p className="text-muted-foreground">
                Train <code className="rounded bg-muted px-1 py-0.5">microsoft/layoutlmv3-base</code> on FUNSD using{' '}
                <code className="rounded bg-muted px-1 py-0.5">backend/scripts/train_layoutlmv3_funsd.ipynb</code> on Google Colab T4 GPU, then extract the downloaded zip into:
              </p>
              <p className="font-mono text-[11px] font-medium text-foreground">backend/models/layoutlmv3-funsd-final/</p>
            </div>
          </div>
        </div>
      )}

      {extract.isPending && (
        <div className="flex items-center justify-center gap-2 py-8 text-xs text-muted-foreground">
          <Loader2 className="size-4 animate-spin text-primary" />
          <span>Running LayoutLMv3 CPU inference...</span>
        </div>
      )}

      {result?.status === 'ok' && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            {(['HEADER', 'QUESTION', 'ANSWER'] as LayoutLMv3Label[]).map((lbl) => (
              <Badge key={lbl} variant="outline" className={cn('gap-1.5 font-medium', LABEL_STYLE[lbl].badge)}>
                <span className={cn('size-2 rounded-full', LABEL_STYLE[lbl].dot)} />
                {lbl}: {result.counts[lbl] ?? 0}
              </Badge>
            ))}
          </div>

          {headers.length > 0 && (
            <div className="space-y-1.5">
              <p className="t-meta text-[11px] font-semibold uppercase tracking-wide">Headers ({headers.length})</p>
              <ul className="space-y-1.5">
                {headers.map((h, idx) => (
                  <li key={`hdr-${idx}`}>
                    <button
                      type="button"
                      onClick={() => onSelectEntity(h)}
                      className="surface flex w-full items-center justify-between gap-2 px-3 py-2 text-left transition-colors hover:bg-accent/50"
                    >
                      <div className="flex min-w-0 items-center gap-2">
                        <Badge variant="outline" className={cn('shrink-0 px-1.5 py-0 text-[10px]', LABEL_STYLE.HEADER.badge)}>
                          HEADER
                        </Badge>
                        <span className="truncate text-xs font-semibold text-foreground">{h.text}</span>
                      </div>
                      <span className="t-meta t-num shrink-0 text-[11px]">p.{h.page} · {Math.round(h.score * 100)}%</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="space-y-1.5">
            <p className="t-meta text-[11px] font-semibold uppercase tracking-wide">Paired Fields ({pairs.length})</p>
            {pairs.length === 0 ? (
              <p className="t-meta py-2 text-xs">No spatial Question → Answer pairs detected.</p>
            ) : (
              <ul className="space-y-1.5">
                {pairs.map((p, idx) => (
                  <li key={`pair-${idx}`}>
                    <button
                      type="button"
                      onClick={() => onSelectPair(p)}
                      className="surface flex w-full items-start justify-between gap-2 px-3 py-2 text-left transition-colors hover:bg-accent/50"
                    >
                      <div className="flex min-w-0 flex-1 flex-wrap items-start gap-1.5 text-xs">
                        <span className="font-medium text-green-700 dark:text-green-300">{p.question}</span>
                        <ArrowRight className="mt-0.5 size-3 shrink-0 text-muted-foreground" />
                        <span className="whitespace-pre-line font-semibold text-orange-700 dark:text-orange-300">{p.answer}</span>
                      </div>
                      <div className="flex shrink-0 items-center gap-1">
                        <Badge variant="outline" className={cn('t-num px-1.5 py-0 text-[10px]', LABEL_STYLE.QUESTION.badge)}>
                          {Math.round(p.question_score * 100)}%
                        </Badge>
                        <Badge variant="outline" className={cn('t-num px-1.5 py-0 text-[10px]', LABEL_STYLE.ANSWER.badge)}>
                          {Math.round(p.answer_score * 100)}%
                        </Badge>
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {tables.length > 0 && (
            <div className="space-y-2">
              <p className="t-meta flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide">
                <Table2 className="size-3.5" /> Detected Tables ({tables.length})
              </p>
              {tables.map((tbl, ti) => (
                <div key={`tbl-${ti}`} className="surface overflow-x-auto">
                  <table className="w-full border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b bg-muted/40">
                        {tbl.headers.map((col, ci) => (
                          <th key={ci} className="px-2.5 py-1.5 font-semibold text-green-700 dark:text-green-300">
                            <button type="button" onClick={() => onSelectCell('HEADER', col)} className="text-left hover:underline">
                              {col.text}
                            </button>
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {tbl.rows.map((row, ri) => (
                        <tr key={ri} className="border-b last:border-b-0">
                          {tbl.headers.map((col, ci) => {
                            const cell = row.cells[col.text]
                            return (
                              <td key={ci} className="px-2.5 py-1.5 align-top">
                                {cell ? (
                                  <button
                                    type="button"
                                    onClick={() => onSelectCell(col.text, cell)}
                                    className="text-left text-orange-700 hover:underline dark:text-orange-300"
                                    title={`${Math.round(cell.score * 100)}% confidence`}
                                  >
                                    {cell.text}
                                  </button>
                                ) : (
                                  <span className="text-muted-foreground">-</span>
                                )}
                              </td>
                            )
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ))}
            </div>
          )}

          {unpaired.length > 0 && (
            <div className="rounded-lg border bg-card">
              <button
                type="button"
                onClick={() => setUnpairedOpen(!unpairedOpen)}
                className="flex w-full items-center justify-between px-3 py-2 text-left text-xs font-medium hover:bg-accent/40"
              >
                <span>Unpaired / Other Entities ({unpaired.length})</span>
                {unpairedOpen ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
              </button>
              {unpairedOpen && (
                <ul className="space-y-1 border-t p-2">
                  {unpaired.map((e, idx) => (
                    <li key={`unp-${idx}`}>
                      <button
                        type="button"
                        onClick={() => onSelectEntity(e)}
                        className="flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-xs transition-colors hover:bg-accent/50"
                      >
                        <div className="flex min-w-0 items-center gap-1.5">
                          <Badge variant="outline" className={cn('shrink-0 px-1.5 py-0 text-[10px]', LABEL_STYLE[e.label].badge)}>
                            {e.label}
                          </Badge>
                          <span className="truncate text-foreground">{e.text}</span>
                        </div>
                        <span className="t-meta t-num shrink-0 text-[11px]">p.{e.page} · {Math.round(e.score * 100)}%</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}

      {!result && !extract.isPending && !notReady && (
        <div className="flex flex-col items-center gap-2 py-6 text-center text-xs text-muted-foreground">
          <Sparkles className="size-5 text-primary/70" />
          <p>Click <strong>Run LayoutLMv3</strong> to compare multimodal extraction against the rule-based pipeline.</p>
        </div>
      )}
    </div>
  )
}
