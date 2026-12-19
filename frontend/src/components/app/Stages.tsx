import { Check, Loader2, Minus, X } from 'lucide-react'
import { cn } from '@/lib/utils'
import { formatDuration } from '@/lib/format'
import type { StageInfo } from '@/types/api'

export function StageIcon({ state }: { state: StageInfo['state'] }) {
  if (state === 'done') return <span className="flex size-[18px] items-center justify-center rounded-full bg-success text-white"><Check className="size-3" strokeWidth={3} /></span>
  if (state === 'active') return <Loader2 className="size-[18px] animate-spin text-primary" />
  if (state === 'failed') return <span className="flex size-[18px] items-center justify-center rounded-full bg-destructive text-white"><X className="size-3" strokeWidth={3} /></span>
  if (state === 'skipped') return <span className="flex size-[18px] items-center justify-center rounded-full bg-muted text-muted-foreground"><Minus className="size-3" /></span>
  return <span className="size-[18px] rounded-full border-2 border-border" />
}

export function StageStrip({ stages, className }: { stages: StageInfo[]; className?: string }) {
  // a skipped stage is not an error: say why, in words, right under the strip (the reason comes from the server)
  const skipNote = stages.find((s) => s.state === 'skipped' && s.note)?.note
  return (
    <div className={className}>
      <ol className="grid grid-cols-5 gap-1" aria-label="Processing stages">
        {stages.map((s) => (
          <li key={s.key} className="flex flex-col items-center gap-1.5 text-center" data-state={s.state} title={s.note ?? undefined}>
            <StageIcon state={s.state} />
            <span className={cn('text-[10.5px] leading-tight', s.state === 'active' ? 'font-medium text-foreground' : 'text-muted-foreground')}>{s.label}</span>
            <span className="t-meta t-num h-3 text-[10px]">{s.state === 'done' ? formatDuration(s.duration_ms) : s.state === 'skipped' ? 'not needed' : ''}</span>
          </li>
        ))}
      </ol>
      {skipNote && (
        <p className="mt-2.5 rounded-md bg-muted/60 px-2.5 py-1.5 text-[11px] leading-snug text-muted-foreground" data-testid="stage-skip-note">
          Image processing and OCR were not needed: this PDF already contains selectable text, which is read directly. That is exact, where OCR would only be an estimate.
        </p>
      )}
    </div>
  )
}
