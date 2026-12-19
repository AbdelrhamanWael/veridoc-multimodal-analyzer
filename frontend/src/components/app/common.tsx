import { type ReactNode } from 'react'
import { AlertTriangle, CheckCircle2, Clock, FileText, Loader2, RefreshCw, XCircle } from 'lucide-react'
import { motion } from 'motion/react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { CONFIDENCE_META, typeMeta } from '@/lib/format'
import type { ConfidenceLevel, Status } from '@/types/api'

export function Logo({ className, size = 28 }: { className?: string; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" className={className} aria-hidden="true">
      <defs>
        <linearGradient id="vd-g" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="oklch(0.62 0.19 255)" />
          <stop offset="1" stopColor="oklch(0.54 0.24 292)" />
        </linearGradient>
      </defs>
      <rect x="1" y="1" width="30" height="30" rx="9" fill="url(#vd-g)" />
      <path d="M10 8.5h8.2L23 13.3V23a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 9 23V10a1.5 1.5 0 0 1 1-1.5Z" fill="white" fillOpacity=".22" />
      <path d="M12.2 17.4l2.6 2.6 5.2-5.6" fill="none" stroke="white" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3 pb-6">
      <div className="min-w-0">
        <h1 className="t-h1">{title}</h1>
        {description && <p className="t-body mt-1 max-w-2xl text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}

export function TypeBadge({ type, className }: { type: string | null | undefined; className?: string }) {
  const m = typeMeta(type)
  return (
    <span
      className={cn('inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium', className)}
      style={{ color: m.color, borderColor: `color-mix(in oklch, ${m.color} 28%, transparent)`, background: `color-mix(in oklch, ${m.color} 9%, transparent)` }}
    >
      <span className="size-1.5 rounded-full" style={{ background: m.color }} />
      {type ? m.label : 'Unclassified'}
    </span>
  )
}

const STATUS_VIEW: Record<Status, { label: string; cls: string; icon: ReactNode }> = {
  uploaded: { label: 'Queued', cls: 'bg-muted text-muted-foreground', icon: <Clock className="size-3" /> },
  processing: { label: 'Processing', cls: 'bg-accent text-accent-foreground', icon: <Loader2 className="size-3 animate-spin" /> },
  completed: { label: 'Completed', cls: 'bg-success-soft text-success', icon: <CheckCircle2 className="size-3" /> },
  failed: { label: 'Failed', cls: 'bg-danger-soft text-destructive', icon: <XCircle className="size-3" /> },
}

export function StatusBadge({ status, className }: { status: Status; className?: string }) {
  const v = STATUS_VIEW[status]
  return (
    <Badge variant="secondary" className={cn('gap-1 border-0 font-medium', v.cls, className)}>
      {v.icon}
      {v.label}
    </Badge>
  )
}

export function ConfidenceBadge({ level, value, className }: { level: ConfidenceLevel; value?: number | null; className?: string }) {
  const m = CONFIDENCE_META[level]
  return (
    <span className={cn('inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[11px] font-medium', m.cls, className)}>
      <span className={cn('size-1.5 rounded-full', m.dot)} />
      {m.label}
      {value !== null && value !== undefined && level !== 'none' && <span className="t-num opacity-80">{Math.round(value * 100)}%</span>}
    </span>
  )
}

export function EmptyState({ icon, title, description, action, className }: { icon?: ReactNode; title: string; description?: string; action?: ReactNode; className?: string }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      className={cn('flex flex-col items-center justify-center rounded-xl border border-dashed bg-card/40 px-6 py-14 text-center', className)}
    >
      <div className="mb-4 flex size-12 items-center justify-center rounded-2xl bg-accent text-accent-foreground">{icon ?? <FileText className="size-6" />}</div>
      <h3 className="t-h2">{title}</h3>
      {description && <p className="t-body mt-1.5 max-w-md text-muted-foreground">{description}</p>}
      {action && <div className="mt-5">{action}</div>}
    </motion.div>
  )
}

export function ErrorState({ title = 'Something went wrong', message, onRetry, className }: { title?: string; message?: string; onRetry?: () => void; className?: string }) {
  return (
    <div role="alert" className={cn('flex flex-col items-center justify-center rounded-xl border border-destructive/25 bg-danger-soft/50 px-6 py-12 text-center', className)}>
      <div className="mb-3 flex size-11 items-center justify-center rounded-2xl bg-danger-soft text-destructive">
        <AlertTriangle className="size-5" />
      </div>
      <h3 className="t-h2">{title}</h3>
      {message && <p className="t-body mt-1 max-w-md text-muted-foreground">{message}</p>}
      {onRetry && (
        <Button variant="outline" size="sm" className="mt-4" onClick={onRetry}>
          <RefreshCw /> Try again
        </Button>
      )}
    </div>
  )
}

export function CardSkeleton({ rows = 3, className }: { rows?: number; className?: string }) {
  return (
    <div className={cn('surface space-y-3 p-5', className)}>
      <Skeleton className="h-4 w-1/3" />
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} className="h-3.5" style={{ width: `${88 - i * 14}%` }} />
      ))}
    </div>
  )
}

export function Stagger({ children, className, delay = 0 }: { children: ReactNode; className?: string; delay?: number }) {
  return (
    <motion.div className={className} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.38, delay, ease: [0.22, 1, 0.36, 1] }}>
      {children}
    </motion.div>
  )
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="rounded border bg-muted px-1.5 py-0.5 font-mono text-[10px] font-medium text-muted-foreground">{children}</kbd>
}
