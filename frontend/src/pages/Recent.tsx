import { Link } from 'react-router'
import { ArrowUpRight, Clock3, Sparkles } from 'lucide-react'
import { Skeleton } from '@/components/ui/skeleton'
import { EmptyState, ErrorState, PageHeader, StatusBadge, TypeBadge } from '@/components/app/common'
import { Thumb } from '@/components/app/DocumentCard'
import { useDocuments } from '@/hooks/queries'
import { dayGroup, formatDuration, relativeTime } from '@/lib/format'
import type { Doc } from '@/types/api'

export default function Recent() {
  const q = useDocuments({ sort: 'uploaded_at', order: 'desc', page_size: 40 })
  const groups = new Map<string, Doc[]>()
  for (const d of q.data?.items ?? []) {
    const g = dayGroup(d.uploaded_at)
    groups.set(g, [...(groups.get(g) ?? []), d])
  }
  return (
    <div>
      <PageHeader title="Recent" description="The latest documents you uploaded, grouped by day." />
      {q.isError && <ErrorState message={q.error.message} onRetry={() => void q.refetch()} />}
      {q.isLoading && <div className="space-y-3">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-16" />)}</div>}
      {q.data && q.data.items.length === 0 && <EmptyState title="Nothing here yet" description="Upload a document and it will show up here." />}
      <div className="space-y-7">
        {[...groups.entries()].map(([g, docs]) => (
          <section key={g}>
            <h2 className="t-label mb-2.5 text-muted-foreground">{g}</h2>
            <ul className="surface divide-y overflow-hidden">
              {docs.map((d) => (
                <li key={d.id} className="group flex items-center gap-4 px-4 py-3 transition-colors hover:bg-muted/50">
                  <Thumb doc={d} className="size-12 shrink-0 rounded-lg border" />
                  <Link to={`/documents/${d.id}`} className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">{d.original_filename}</p>
                    <p className="t-meta flex items-center gap-1.5"><Clock3 className="size-3" /> {relativeTime(d.uploaded_at)}{d.processing_ms ? ` - processed in ${formatDuration(d.processing_ms)}` : ''}</p>
                  </Link>
                  <span className="hidden sm:block">{d.status === 'completed' ? <TypeBadge type={d.document_type} /> : <StatusBadge status={d.status} />}</span>
                  {d.status === 'completed' && (
                    <Link to={`/assistant/${d.id}`} className="hidden items-center gap-1 rounded-md px-2 py-1 text-xs text-muted-foreground opacity-0 transition-opacity hover:bg-accent hover:text-accent-foreground group-hover:opacity-100 sm:flex"><Sparkles className="size-3.5" /> Ask</Link>
                  )}
                  <Link to={`/documents/${d.id}`} aria-label={`Open ${d.original_filename}`}><ArrowUpRight className="size-4 text-muted-foreground" /></Link>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </div>
  )
}
