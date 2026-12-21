import { useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { AlertCircle, AlertTriangle, Layers, Loader2, Palette, Play, Stamp } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { qk, useExtractCombined, useYoloStatus } from '@/hooks/queries'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/store/ui'
import type { CombinedResult, DocDetail, OverlapWarning } from '@/types/api'

const YOLO_BADGE: Record<string, string> = {
  SIGNATURE: 'border-purple-600/40 bg-purple-600/10 text-purple-700 dark:text-purple-300',
  STAMP: 'border-red-600/40 bg-red-600/10 text-red-700 dark:text-red-300',
  LOGO: 'border-cyan-600/40 bg-cyan-600/10 text-cyan-700 dark:text-cyan-300',
}

export function CombinedAIPanel({ doc, active }: { doc: DocDetail; active: boolean }) {
  const qc = useQueryClient()
  const yoloStatus = useYoloStatus()
  const combined = useExtractCombined(doc.id)
  const cached = qc.getQueryData<CombinedResult>(qk.combined(doc.id))
  const result = combined.data ?? cached

  const [conf, setConf] = useState(0.25)
  const [iou, setIou] = useState(0.45)
  const [showText, setShowText] = useState(true)
  const [showYolo, setShowYolo] = useState(true)
  const [showHsv, setShowHsv] = useState(true)

  const { jumpTo, setLayoutlmv3Entities, setCombinedOverlay } = useWorkspace()

  useEffect(() => {
    if (active && !result && !combined.isPending) {
      combined.mutate({ conf, iou })
    }
  }, [active, result, combined, conf, iou])

  useEffect(() => {
    if (!active) {
      setLayoutlmv3Entities(null)
      setCombinedOverlay(null)
      return
    }
    if (!result) return
    setLayoutlmv3Entities(showText ? (result.layoutlmv3.entities ?? []) : null)
    setCombinedOverlay({
      yolo: showYolo ? (result.yolo.detections ?? []) : [],
      hsv: showHsv ? (result.hsv.boxes ?? []) : [],
    })
  }, [active, result, showText, showYolo, showHsv, setLayoutlmv3Entities, setCombinedOverlay])

  const onSelectWarning = (w: OverlapWarning) => {
    jumpTo({
      id: `ov-${w.page}-${w.text.slice(0, 10)}`,
      label: w.visual_label,
      boxes: [w.visual_bbox, w.text_bbox],
      tone: 'evidence',
    })
  }

  const yoloNotReady = result?.yolo.status === 'model_not_ready' || (yoloStatus.data && !yoloStatus.data.ready)

  return (
    <div className="space-y-4 p-4">
      <div className="surface space-y-3 p-3.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold">
            <Layers className="size-3.5 text-primary" />
            <span>Combined AI (Late Fusion)</span>
          </div>
          <Button size="sm" variant="outline" className="h-7 gap-1.5 px-2.5 text-xs" disabled={combined.isPending} onClick={() => combined.mutate({ conf, iou })}>
            {combined.isPending ? <Loader2 className="size-3 animate-spin" /> : <Play className="size-3" />}
            {result ? 'Re-run Fusion' : 'Run Fusion'}
          </Button>
        </div>

        <div className="flex flex-wrap gap-2 text-xs">
          <label className="flex cursor-pointer items-center gap-1.5 rounded-md border bg-muted/30 px-2 py-1">
            <input type="checkbox" checked={showText} onChange={(e) => setShowText(e.target.checked)} className="accent-primary" />
            <span>LayoutLMv3 Text</span>
          </label>
          <label className="flex cursor-pointer items-center gap-1.5 rounded-md border bg-muted/30 px-2 py-1">
            <input type="checkbox" checked={showYolo} onChange={(e) => setShowYolo(e.target.checked)} className="accent-purple-600" />
            <span>YOLO Signs/Stamps</span>
          </label>
          <label className="flex cursor-pointer items-center gap-1.5 rounded-md border bg-muted/30 px-2 py-1">
            <input type="checkbox" checked={showHsv} onChange={(e) => setShowHsv(e.target.checked)} className="accent-amber-500" />
            <span>HSV Color Ink</span>
          </label>
        </div>

        <div className="grid grid-cols-2 gap-3 text-[11px]">
          <label className="space-y-1">
            <div className="flex justify-between">
              <span className="text-muted-foreground">YOLO Conf</span>
              <span className="t-num font-semibold">{conf.toFixed(2)}</span>
            </div>
            <input type="range" min={0.05} max={0.95} step={0.05} value={conf} onChange={(e) => setConf(parseFloat(e.target.value))} className="w-full accent-primary" />
          </label>
          <label className="space-y-1">
            <div className="flex justify-between">
              <span className="text-muted-foreground">NMS IoU</span>
              <span className="t-num font-semibold">{iou.toFixed(2)}</span>
            </div>
            <input type="range" min={0.10} max={0.95} step={0.05} value={iou} onChange={(e) => setIou(parseFloat(e.target.value))} className="w-full accent-primary" />
          </label>
        </div>

        <div className="flex flex-wrap gap-1.5 text-[10px]">
          <span className="rounded border border-blue-500/40 bg-blue-500/10 px-1.5 py-0.5 text-blue-700 dark:text-blue-300">Blue: HEADER</span>
          <span className="rounded border border-green-600/40 bg-green-600/10 px-1.5 py-0.5 text-green-700 dark:text-green-300">Green: QUESTION</span>
          <span className="rounded border border-orange-500/40 bg-orange-500/10 px-1.5 py-0.5 text-orange-700 dark:text-orange-300">Orange: ANSWER</span>
          <span className="rounded border border-purple-600/40 bg-purple-600/10 px-1.5 py-0.5 text-purple-700 dark:text-purple-300">Purple: SIGNATURE</span>
          <span className="rounded border border-red-600/40 bg-red-600/10 px-1.5 py-0.5 text-red-700 dark:text-red-300">Red: STAMP</span>
          <span className="rounded border border-cyan-600/40 bg-cyan-600/10 px-1.5 py-0.5 text-cyan-700 dark:text-cyan-300">Cyan: LOGO</span>
        </div>
      </div>

      {yoloNotReady && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs">
          <div className="flex items-start gap-2">
            <AlertCircle className="mt-0.5 size-4 shrink-0 text-amber-600 dark:text-amber-400" />
            <div className="space-y-1">
              <p className="font-semibold text-foreground">YOLO weights not installed (LayoutLMv3 + HSV still active)</p>
              <p className="text-muted-foreground">
                Train YOLO11n via <code className="rounded bg-muted px-1 py-0.5">backend/scripts/train_yolo_doc_elements.ipynb</code> and place <code className="rounded bg-muted px-1 py-0.5">best.pt</code> at:
              </p>
              <p className="font-mono text-[11px] font-medium text-foreground">backend/models/yolo-doc-elements/best.pt</p>
            </div>
          </div>
        </div>
      )}

      {combined.isPending && (
        <div className="flex items-center justify-center gap-2 py-8 text-xs text-muted-foreground">
          <Loader2 className="size-4 animate-spin text-primary" />
          <span>Running Combined AI (LayoutLMv3 + YOLO + HSV)...</span>
        </div>
      )}

      {result && (
        <div className="space-y-4">
          <div className="space-y-1.5">
            <p className="t-meta flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide">
              <AlertTriangle className="size-3.5 text-amber-600" /> Overlap Warnings (IoU ≥ 0.15) ({result.overlap_warnings.length})
            </p>
            {result.overlap_warnings.length === 0 ? (
              <p className="t-meta text-xs">No visual/ink overlap with extracted text regions detected.</p>
            ) : (
              <ul className="space-y-1.5">
                {result.overlap_warnings.map((w, idx) => (
                  <li key={`ov-${idx}`}>
                    <button
                      type="button"
                      onClick={() => onSelectWarning(w)}
                      className="w-full rounded-lg border border-amber-500/40 bg-amber-500/10 p-2.5 text-left text-xs transition-colors hover:bg-amber-500/20"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-foreground">{w.source.toUpperCase()} {w.visual_label} ↔ {w.text_label}</span>
                        <Badge variant="outline" className="t-num px-1.5 py-0 text-[10px]">IoU {w.iou.toFixed(2)}</Badge>
                      </div>
                      <p className="mt-1 text-[11px] text-muted-foreground">{w.message}</p>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="space-y-1.5">
            <p className="t-meta flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide">
              <Palette className="size-3.5" /> HSV Color Ink ({result.hsv.boxes.length} regions · {(result.hsv.max_coverage_ratio * 100).toFixed(2)}% max coverage)
            </p>
            <div className="flex flex-wrap gap-1.5 text-xs">
              {Object.entries(result.hsv.counts).map(([color, cnt]) => (
                <Badge key={color} variant="outline" className="text-[11px] capitalize">
                  {color}: {cnt}
                </Badge>
              ))}
            </div>
          </div>

          {result.yolo.status === 'ok' && (
            <div className="space-y-1.5">
              <p className="t-meta flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide">
                <Stamp className="size-3.5" /> YOLO Visual Detections ({result.yolo.detections.length} · {result.yolo.latency_ms} ms)
              </p>
              {result.yolo.detections.length === 0 ? (
                <p className="t-meta text-xs">No signatures, stamps, or logos detected at conf ≥ {conf.toFixed(2)}.</p>
              ) : (
                <ul className="space-y-1.5">
                  {result.yolo.detections.map((d, idx) => (
                    <li key={`yd-${idx}`}>
                      <button
                        type="button"
                        onClick={() => jumpTo({ id: `yolo-${idx}`, label: d.label, boxes: [d.bbox], tone: 'field' })}
                        className="surface flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs hover:bg-accent/50"
                      >
                        <Badge variant="outline" className={cn('px-1.5 py-0 text-[10px]', YOLO_BADGE[d.label] ?? '')}>{d.label}</Badge>
                        <span className="t-meta t-num">p.{d.page} · {Math.round(d.confidence * 100)}%</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
