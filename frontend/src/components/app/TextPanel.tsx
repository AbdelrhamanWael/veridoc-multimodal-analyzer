import { useState } from 'react'
import { Check, Copy } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { ErrorState } from '@/components/app/common'
import { usePage } from '@/hooks/queries'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/store/ui'
import type { DocDetail } from '@/types/api'

/** The recognized text of the current page, line by line. Clicking a line highlights it on the page. */
export function TextPanel({ doc }: { doc: DocDetail }) {
  const { page, highlight, jumpTo } = useWorkspace()
  const q = usePage(doc.id, page, false)
  const [copied, setCopied] = useState(false)
  const meta = doc.pages[page - 1]

  const copy = async () => {
    if (!q.data) return
    await navigator.clipboard.writeText(q.data.text)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }

  return (
    <div className="p-4" data-testid="text-panel">
      <div className="mb-3 flex items-center justify-between gap-2">
        <div>
          <h2 className="t-h2">Page {page} text</h2>
          <p className="t-meta mt-0.5">
            {meta?.source === 'native' ? 'Read from the PDF text layer' : `Recognized with OCR${meta?.ocr_confidence != null ? `, mean confidence ${meta.ocr_confidence.toFixed(0)}` : ''}`}
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void copy()} disabled={!q.data}>{copied ? <Check /> : <Copy />} Copy</Button>
      </div>
      {q.isLoading && <div className="space-y-2">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-5" style={{ width: `${90 - (i % 4) * 14}%` }} />)}</div>}
      {q.isError && <ErrorState message={q.error.message} onRetry={() => void q.refetch()} />}
      {q.data && q.data.lines.length === 0 && <p className="t-meta py-8 text-center">No text was found on this page.</p>}
      <ol className="surface divide-y overflow-hidden font-mono text-[12.5px] leading-relaxed">
        {q.data?.lines.map((l) => {
          const id = `line-${page}-${l.index}`
          return (
            <li key={l.index}>
              <button type="button" onClick={() => jumpTo({ id, label: l.text, boxes: [{ page, x0: l.box[0], y0: l.box[1], x1: l.box[2], y1: l.box[3] }], tone: 'field' })}
                className={cn('flex w-full gap-3 px-3 py-1.5 text-left transition-colors hover:bg-muted/60', highlight?.id === id && 'bg-accent')}>
                <span className="t-num w-6 shrink-0 select-none text-right text-muted-foreground/60">{l.index + 1}</span>
                <span className="min-w-0 flex-1 whitespace-pre-wrap break-words">{l.text}</span>
              </button>
            </li>
          )
        })}
      </ol>
    </div>
  )
}
