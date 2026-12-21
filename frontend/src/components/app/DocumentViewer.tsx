import { useEffect, useMemo, useRef, useState } from 'react'
import { Document, Page } from 'react-pdf'
import '@/lib/pdf'
import { ChevronLeft, ChevronRight, Eye, EyeOff, Info, Layers, Loader2, Maximize2, ScanLine, ZoomIn, ZoomOut } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { ErrorState } from '@/components/app/common'
import { usePage } from '@/hooks/queries'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/store/ui'
import type { DocDetail, PageBox } from '@/types/api'

const confColor = (c: number) => (c >= 80 ? 'var(--success)' : c >= 60 ? 'var(--warning)' : 'var(--destructive)')
const lmv3Colors = { HEADER: '#2563eb', QUESTION: '#16a34a', ANSWER: '#ea580c' } as const
const yoloColors: Record<string, string> = { SIGNATURE: '#9333ea', STAMP: '#dc2626', LOGO: '#0891b2' }
const hsvColors: Record<string, string> = { blue: '#2563eb', red: '#dc2626', yellow: '#eab308' }

function Overlay({ doc, page, width, height }: { doc: DocDetail; page: number; width: number; height: number }) {
  const { highlight, showOcr, variant, layoutlmv3Entities, combinedOverlay } = useWorkspace()
  const words = usePage(doc.id, page, true, showOcr && variant === 'original')
  const boxes: PageBox[] = (highlight?.boxes ?? []).filter((b) => b.page === page)
  const lmv3Boxes = (layoutlmv3Entities ?? []).filter((e) => e.page === page)
  const yoloBoxes = (combinedOverlay?.yolo ?? []).filter((d) => d.page === page)
  const hsvBoxes = (combinedOverlay?.hsv ?? []).filter((h) => h.page === page)
  const tone = highlight?.tone === 'evidence' ? 'var(--ai-to)' : 'var(--primary)'
  const pad = 3

  return (
    <div className="pointer-events-none absolute inset-0" style={{ width, height }} aria-hidden={boxes.length === 0 && lmv3Boxes.length === 0 && yoloBoxes.length === 0 && hsvBoxes.length === 0}>
      {showOcr && variant === 'original' && words.data?.lines.flatMap((l) => l.words ?? []).map((w, i) => (
        <span key={i} className="absolute rounded-[2px]" title={`${w.text} (${Math.round(w.conf)})`}
          style={{ left: `${w.box[0] * 100}%`, top: `${w.box[1] * 100}%`, width: `${(w.box[2] - w.box[0]) * 100}%`, height: `${(w.box[3] - w.box[1]) * 100}%`, outline: `1px solid ${confColor(w.conf)}`, background: `color-mix(in oklch, ${confColor(w.conf)} 10%, transparent)` }} />
      ))}
      {variant === 'original' && hsvBoxes.map((h, i) => {
        const c = hsvColors[h.color] ?? '#eab308'
        return (
          <span key={`hsv-${i}`} className="absolute rounded-[3px]" title={`HSV ${h.color} ink`}
            style={{
              left: `${h.bbox.x0 * 100}%`, top: `${h.bbox.y0 * 100}%`,
              width: `${(h.bbox.x1 - h.bbox.x0) * 100}%`, height: `${(h.bbox.y1 - h.bbox.y0) * 100}%`,
              border: `1.5px dashed ${c}`, background: `color-mix(in srgb, ${c} 10%, transparent)`,
            }} />
        )
      })}
      {variant === 'original' && yoloBoxes.map((d, i) => {
        const c = yoloColors[d.label] ?? '#9333ea'
        return (
          <span key={`yolo-${i}`} className="absolute rounded-[4px]" title={`YOLO ${d.label} (${Math.round(d.confidence * 100)}%)`}
            style={{
              left: `${d.bbox.x0 * 100}%`, top: `${d.bbox.y0 * 100}%`,
              width: `${(d.bbox.x1 - d.bbox.x0) * 100}%`, height: `${(d.bbox.y1 - d.bbox.y0) * 100}%`,
              border: `2px solid ${c}`, background: `color-mix(in srgb, ${c} 14%, transparent)`,
            }} />
        )
      })}
      {variant === 'original' && lmv3Boxes.map((e, i) => {
        const c = lmv3Colors[e.label]
        return (
          <span key={`lmv3-${i}`} className="absolute rounded-[3px]" title={`${e.label}: ${e.text} (${Math.round(e.score * 100)}%)`}
            style={{
              left: `${e.bbox.x0 * 100}%`, top: `${e.bbox.y0 * 100}%`,
              width: `${(e.bbox.x1 - e.bbox.x0) * 100}%`, height: `${(e.bbox.y1 - e.bbox.y0) * 100}%`,
              border: `1.5px solid ${c}`, background: `color-mix(in srgb, ${c} 12%, transparent)`,
            }} />
        )
      })}
      <AnimatePresence>
        {variant === 'original' && boxes.map((b, i) => (
          <motion.span
            key={`${highlight?.id}-${i}`}
            data-highlight="true"
            initial={{ opacity: 0, scale: 1.06 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0 }}
            transition={{ type: 'spring', stiffness: 380, damping: 26 }}
            className="absolute rounded-[4px]"
            style={{
              left: `calc(${b.x0 * 100}% - ${pad}px)`, top: `calc(${b.y0 * 100}% - ${pad}px)`,
              width: `calc(${(b.x1 - b.x0) * 100}% + ${pad * 2}px)`, height: `calc(${(b.y1 - b.y0) * 100}% + ${pad * 2}px)`,
              border: `2px solid ${tone}`, background: `color-mix(in oklch, ${tone} 16%, transparent)`, boxShadow: `0 0 0 4px color-mix(in oklch, ${tone} 14%, transparent)`,
            }}
          />
        ))}
      </AnimatePresence>
    </div>
  )
}

export function DocumentViewer({ doc, className }: { doc: DocDetail; className?: string }) {
  const { page, setPage, zoom, setZoom, showOcr, setShowOcr, variant, setVariant, highlight } = useWorkspace()
  const scroller = useRef<HTMLDivElement>(null)
  const [avail, setAvail] = useState(560)
  const [loading, setLoading] = useState(true)
  const [pdfError, setPdfError] = useState<string | null>(null)
  const isPdf = doc.mime_type === 'application/pdf'
  const meta = doc.pages[Math.min(Math.max(page, 1), doc.pages.length) - 1]
  const hasProcessed = !!meta?.has_processed_image
  const effectiveVariant = hasProcessed ? variant : 'original'
  const width = Math.max(240, avail) * zoom
  const height = meta ? width * (meta.height / meta.width) : width * 1.4

  useEffect(() => {
    const el = scroller.current
    if (!el) return
    const ro = new ResizeObserver(() => setAvail(el.clientWidth - 40))
    ro.observe(el)
    setAvail(el.clientWidth - 40)
    return () => ro.disconnect()
  }, [])

  useEffect(() => setLoading(true), [page, effectiveVariant, doc.id])

  // bring the highlighted region into view
  useEffect(() => {
    if (!highlight) return
    const t = setTimeout(() => scroller.current?.querySelector('[data-highlight="true"]')?.scrollIntoView({ block: 'center', inline: 'center', behavior: 'smooth' }), 120)
    return () => clearTimeout(t)
  }, [highlight, page])

  // ctrl + wheel zoom, drag to pan
  useEffect(() => {
    const el = scroller.current
    if (!el) return
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey) return
      e.preventDefault()
      setZoom(useWorkspace.getState().zoom * (e.deltaY < 0 ? 1.1 : 0.9))
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [setZoom])
  const drag = useRef<{ x: number; y: number; l: number; t: number } | null>(null)

  const imgUrl = useMemo(() => api.documents.pageImageUrl(doc.id, page, effectiveVariant, Math.min(2400, Math.ceil(width * 1.5))), [doc.id, page, effectiveVariant, width])
  const steps = (meta?.page_metadata?.steps ?? []) as string[]

  return (
    <div className={cn('flex h-full min-h-0 flex-col bg-muted/40', className)}>
      <div className="flex flex-wrap items-center gap-1.5 border-b bg-card px-3 py-2">
        <Button variant="ghost" size="icon-sm" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft /></Button>
        <span className="t-num min-w-[72px] text-center text-xs font-medium" data-testid="page-indicator">Page {page} / {doc.page_count}</span>
        <Button variant="ghost" size="icon-sm" aria-label="Next page" disabled={page >= doc.page_count} onClick={() => setPage(page + 1)}><ChevronRight /></Button>
        <span className="mx-1 h-4 w-px bg-border" />
        <Button variant="ghost" size="icon-sm" aria-label="Zoom out" onClick={() => setZoom(zoom / 1.2)}><ZoomOut /></Button>
        <button type="button" onClick={() => setZoom(1)} className="t-num w-11 text-center text-xs text-muted-foreground hover:text-foreground" aria-label="Reset zoom">{Math.round(zoom * 100)}%</button>
        <Button variant="ghost" size="icon-sm" aria-label="Zoom in" onClick={() => setZoom(zoom * 1.2)}><ZoomIn /></Button>
        <Button variant="ghost" size="icon-sm" aria-label="Fit to width" onClick={() => setZoom(1)}><Maximize2 /></Button>
        <div className="ml-auto flex items-center gap-1.5">
          {hasProcessed && (
            <ToggleGroup type="single" size="sm" variant="outline" value={effectiveVariant} onValueChange={(v) => v && setVariant(v as 'original' | 'processed')} aria-label="Image version">
              <ToggleGroupItem value="original" className="h-7 px-2.5 text-xs">Original</ToggleGroupItem>
              <ToggleGroupItem value="processed" className="h-7 px-2.5 text-xs">Processed</ToggleGroupItem>
            </ToggleGroup>
          )}
          <Tooltip>
            <TooltipTrigger asChild>
              <Button variant={showOcr ? 'secondary' : 'ghost'} size="sm" className="h-7 gap-1.5 px-2 text-xs" aria-pressed={showOcr} onClick={() => setShowOcr(!showOcr)}>
                {showOcr ? <Eye /> : <EyeOff />} OCR boxes
              </Button>
            </TooltipTrigger>
            <TooltipContent>Word boxes colored by recognition confidence: green 80+, amber 60-79, red below 60</TooltipContent>
          </Tooltip>
          <Popover>
            <PopoverTrigger asChild><Button variant="ghost" size="icon-sm" aria-label="Page details"><Info /></Button></PopoverTrigger>
            <PopoverContent align="end" className="w-72 text-xs">
              <p className="mb-2 font-medium">Page {page} details</p>
              <dl className="space-y-1.5 text-muted-foreground">
                <div className="flex justify-between"><dt>Text source</dt><dd className="font-medium text-foreground">{meta?.source === 'native' ? 'Native PDF text' : 'OCR (Tesseract)'}</dd></div>
                <div className="flex justify-between"><dt>Words</dt><dd className="t-num font-medium text-foreground">{meta?.word_count ?? '-'}</dd></div>
                {meta?.ocr_confidence != null && <div className="flex justify-between"><dt>Mean OCR confidence</dt><dd className="t-num font-medium text-foreground">{meta.ocr_confidence.toFixed(1)}</dd></div>}
              </dl>
              {steps.length > 0 && (
                <div className="mt-3 border-t pt-3">
                  <p className="mb-1.5 flex items-center gap-1.5 font-medium"><ScanLine className="size-3.5" /> Preprocessing applied</p>
                  <ul className="list-inside list-disc text-muted-foreground">{steps.map((s) => <li key={s}>{s}</li>)}</ul>
                </div>
              )}
              {steps.length === 0 && meta?.source === 'ocr' && <p className="mt-3 border-t pt-3 text-muted-foreground">The image was clean enough that no correction was applied.</p>}
            </PopoverContent>
          </Popover>
        </div>
      </div>

      <div className="relative flex min-h-0 flex-1">
        {doc.page_count > 1 && (
          <ol className="hidden w-[84px] shrink-0 space-y-2 overflow-y-auto border-r bg-card/60 p-2 xl:block" aria-label="Pages">
            {doc.pages.map((p) => (
              <li key={p.page_number}>
                <button type="button" onClick={() => setPage(p.page_number)} aria-label={`Go to page ${p.page_number}`} aria-current={p.page_number === page}
                  className={cn('group relative block w-full overflow-hidden rounded-md border-2 transition-colors', p.page_number === page ? 'border-primary' : 'border-transparent hover:border-border')}>
                  <img src={api.documents.pageImageUrl(doc.id, p.page_number, 'original', 160)} alt="" loading="lazy" className="w-full bg-white" />
                  <span className="absolute bottom-0.5 right-1 rounded bg-black/55 px-1 text-[10px] text-white">{p.page_number}</span>
                </button>
              </li>
            ))}
          </ol>
        )}
        <div
          ref={scroller}
          className={cn('min-w-0 flex-1 overflow-auto p-5', zoom > 1 && 'cursor-grab active:cursor-grabbing')}
          onPointerDown={(e) => { if (zoom > 1 && e.button === 0) drag.current = { x: e.clientX, y: e.clientY, l: e.currentTarget.scrollLeft, t: e.currentTarget.scrollTop } }}
          onPointerMove={(e) => { if (drag.current) { e.currentTarget.scrollLeft = drag.current.l - (e.clientX - drag.current.x); e.currentTarget.scrollTop = drag.current.t - (e.clientY - drag.current.y) } }}
          onPointerUp={() => { drag.current = null }}
          onPointerLeave={() => { drag.current = null }}
          data-testid="viewer-scroll"
        >
          <div className="relative mx-auto bg-white shadow-[var(--shadow-pop)] ring-1 ring-black/5" style={{ width, minHeight: height }} data-testid="page-frame">
            {isPdf && effectiveVariant === 'original' ? (
              pdfError ? <ErrorState title="Could not render this PDF" message={pdfError} className="m-4 bg-white" /> : (
                <Document file={api.documents.fileUrl(doc.id)} loading={null} error={null} onLoadError={(e) => setPdfError(e.message)} onLoadSuccess={() => setPdfError(null)}>
                  <Page pageNumber={page} width={width} renderTextLayer={false} renderAnnotationLayer={false} loading={null} onRenderSuccess={() => setLoading(false)} onRenderError={(e) => setPdfError(e.message)} />
                </Document>
              )
            ) : (
              <img src={imgUrl} alt={`Page ${page} of ${doc.original_filename}`} className="block w-full select-none" draggable={false} onLoad={() => setLoading(false)} onError={() => setLoading(false)} />
            )}
            {loading && (
              <div className="absolute inset-0 flex items-center justify-center bg-white/70"><Loader2 className="size-6 animate-spin text-primary" /></div>
            )}
            <Overlay doc={doc} page={page} width={width} height={height} />
          </div>
          {effectiveVariant === 'processed' && (
            <p className="t-meta mx-auto mt-3 flex max-w-md items-center justify-center gap-1.5 text-center"><Layers className="size-3.5" /> This is the corrected image the OCR read. Field highlights are shown on the Original view.</p>
          )}
        </div>
      </div>
    </div>
  )
}
