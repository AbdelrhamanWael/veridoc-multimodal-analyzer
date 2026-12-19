import { useState } from 'react'
import { Link } from 'react-router'
import { FileText, Layers, MoreVertical, RefreshCw, Trash2 } from 'lucide-react'
import { motion } from 'motion/react'
import { api } from '@/lib/api'
import { formatBytes, formatDate, relativeTime } from '@/lib/format'
import { cn } from '@/lib/utils'
import { Checkbox } from '@/components/ui/checkbox'
import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { StatusBadge, TypeBadge } from '@/components/app/common'
import type { Doc } from '@/types/api'

export function Thumb({ doc, className }: { doc: Doc; className?: string }) {
  const [failed, setFailed] = useState(false)
  const show = doc.status === 'completed' && doc.thumbnail_url && !failed
  return (
    <div className={cn('relative flex items-center justify-center overflow-hidden bg-muted', className)}>
      {show ? (
        <img src={api.documents.thumbnailUrl(doc.id)} alt="" loading="lazy" onError={() => setFailed(true)} className="size-full object-cover object-top" />
      ) : (
        <FileText className="size-7 text-muted-foreground/50" />
      )}
      {doc.status === 'processing' && <div className="skeleton-shimmer absolute inset-0" />}
    </div>
  )
}

interface Props {
  doc: Doc
  selected?: boolean
  onSelect?: (v: boolean) => void
  onDelete: (d: Doc) => void
  onReprocess?: (d: Doc) => void
  index?: number
}

export function DocumentCard({ doc, selected, onSelect, onDelete, onReprocess, index = 0 }: Props) {
  return (
    <motion.article
      layout
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, delay: Math.min(index, 8) * 0.03 }}
      whileHover={{ y: -2 }}
      className={cn('group surface relative overflow-hidden transition-shadow hover:shadow-[var(--shadow-pop)]', selected && 'ring-2 ring-primary')}
      data-testid="document-card"
    >
      <Link to={`/documents/${doc.id}`} className="block outline-none focus-visible:ring-2 focus-visible:ring-ring" aria-label={`Open ${doc.original_filename}`}>
        <Thumb doc={doc} className="h-36 border-b" />
        <div className="space-y-2.5 p-4 pb-3">
          <p className="truncate text-sm font-medium" title={doc.original_filename}>{doc.original_filename}</p>
          <div className="flex flex-wrap items-center gap-1.5">
            {doc.status === 'completed' ? <TypeBadge type={doc.document_type} /> : <StatusBadge status={doc.status} />}
            {doc.status === 'completed' && doc.field_count > 0 && <span className="t-meta">{doc.field_count} fields</span>}
          </div>
          <div className="t-meta flex items-center justify-between">
            <span className="flex items-center gap-1"><Layers className="size-3" /> {doc.page_count} {doc.page_count === 1 ? 'page' : 'pages'} - {formatBytes(doc.file_size)}</span>
            <span title={formatDate(doc.uploaded_at)}>{relativeTime(doc.uploaded_at)}</span>
          </div>
        </div>
      </Link>
      {onSelect && (
        <div className={cn('absolute left-3 top-3 rounded-md bg-card/90 p-1 shadow-sm backdrop-blur transition-opacity', selected ? 'opacity-100' : 'opacity-0 group-hover:opacity-100 focus-within:opacity-100')}>
          <Checkbox checked={!!selected} onCheckedChange={(v) => onSelect(v === true)} aria-label={`Select ${doc.original_filename}`} />
        </div>
      )}
      <div className="absolute right-2 top-2 opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100 data-[open=true]:opacity-100">
        <RowMenu doc={doc} onDelete={onDelete} onReprocess={onReprocess} />
      </div>
    </motion.article>
  )
}

export function RowMenu({ doc, onDelete, onReprocess }: { doc: Doc; onDelete: (d: Doc) => void; onReprocess?: (d: Doc) => void }) {
  const busy = doc.status === 'processing' || doc.status === 'uploaded'
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="secondary" size="icon-sm" aria-label={`Actions for ${doc.original_filename}`} className="bg-card/90 shadow-sm backdrop-blur"><MoreVertical /></Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-44">
        {onReprocess && <DropdownMenuItem disabled={busy} onClick={() => onReprocess(doc)}><RefreshCw /> Reprocess</DropdownMenuItem>}
        <DropdownMenuItem variant="destructive" onClick={() => onDelete(doc)}><Trash2 /> Delete</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
