import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { ChevronLeft, ChevronRight, FileSearch, LayoutGrid, List, RefreshCw, Search, Trash2, UploadCloud, X } from 'lucide-react'
import { AnimatePresence } from 'motion/react'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { Skeleton } from '@/components/ui/skeleton'
import { EmptyState, ErrorState, PageHeader, StatusBadge, TypeBadge } from '@/components/app/common'
import { DocumentCard, RowMenu, Thumb } from '@/components/app/DocumentCard'
import { DeleteDialog } from '@/components/app/DeleteDialog'
import type { ListParams } from '@/lib/api'
import { useDeleteDocuments, useDocuments, useReprocess, useSettings } from '@/hooks/queries'
import { DOC_TYPES, formatBytes, formatDate, percent, typeMeta } from '@/lib/format'
import { useUi } from '@/store/ui'
import type { Doc } from '@/types/api'

const PAGE_SIZE = 12

export default function Documents() {
  const [sp, setSp] = useSearchParams()
  const setUpload = useUi((s) => s.setUploadOpen)
  const { data: settings } = useSettings()
  const [view, setView] = useState<'grid' | 'table' | null>(null)
  const effectiveView = view ?? settings?.values.default_view ?? 'grid'
  const [searchText, setSearchText] = useState(sp.get('q') ?? '')
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [toDelete, setToDelete] = useState<Doc[] | null>(null)

  const type = sp.get('type') ?? 'all'
  const status = sp.get('status') ?? 'all'
  const rawSort = sp.get('sort')
  const sort: NonNullable<ListParams['sort']> = rawSort === 'name' || rawSort === 'type' || rawSort === 'size' ? rawSort : 'uploaded_at'
  const order = (sp.get('order') ?? 'desc') as 'asc' | 'desc'
  const page = Number(sp.get('page') ?? 1)
  const q = sp.get('q') ?? ''

  const update = (patch: Record<string, string | null>) => {
    const n = new URLSearchParams(sp)
    for (const [k, v] of Object.entries(patch)) (v === null || v === 'all' || v === '') ? n.delete(k) : n.set(k, v)
    if (!('page' in patch)) n.delete('page')
    setSp(n, { replace: true })
    setSelected(new Set())
  }

  useEffect(() => {
    const t = setTimeout(() => { if (searchText !== q) update({ q: searchText || null }) }, 300)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchText])

  const list = useDocuments({ search: q || undefined, type, status, sort, order, page, page_size: PAGE_SIZE })
  const del = useDeleteDocuments()
  const re = useReprocess()
  const items = list.data?.items ?? []
  const total = list.data?.total ?? 0
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const allSelected = items.length > 0 && items.every((d) => selected.has(d.id))
  const filtered = !!q || type !== 'all' || status !== 'all'
  const selectedDocs = useMemo(() => items.filter((d) => selected.has(d.id)), [items, selected])

  const toggle = (id: string, v: boolean) => setSelected((s) => { const n = new Set(s); v ? n.add(id) : n.delete(id); return n })

  return (
    <div>
      <PageHeader title="All documents" description="Search by file name, summary, extracted value or page text." actions={<Button onClick={() => setUpload(true)}><UploadCloud /> Upload</Button>} />

      <div className="mb-5 flex flex-wrap items-center gap-2.5">
        <div className="relative min-w-[220px] flex-1 sm:max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input value={searchText} onChange={(e) => setSearchText(e.target.value)} placeholder="Search documents" className="h-9 pl-9" aria-label="Search documents" />
          {searchText && <button type="button" aria-label="Clear search" onClick={() => setSearchText('')} className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"><X className="size-4" /></button>}
        </div>
        <Select value={type} onValueChange={(v) => update({ type: v })}>
          <SelectTrigger className="h-9 w-[180px]" aria-label="Filter by type"><SelectValue placeholder="All types" /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All types</SelectItem>
            {DOC_TYPES.map((t) => <SelectItem key={t} value={t}>{typeMeta(t).label}</SelectItem>)}
          </SelectContent>
        </Select>
        <Select value={status} onValueChange={(v) => update({ status: v })}>
          <SelectTrigger className="h-9 w-[150px]" aria-label="Filter by status"><SelectValue placeholder="All statuses" /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All statuses</SelectItem>
            <SelectItem value="completed">Completed</SelectItem>
            <SelectItem value="processing">Processing</SelectItem>
            <SelectItem value="uploaded">Queued</SelectItem>
            <SelectItem value="failed">Failed</SelectItem>
          </SelectContent>
        </Select>
        <Select value={`${sort}:${order}`} onValueChange={(v) => { const [s, o] = v.split(':'); update({ sort: s, order: o }) }}>
          <SelectTrigger className="h-9 w-[170px]" aria-label="Sort"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="uploaded_at:desc">Newest first</SelectItem>
            <SelectItem value="uploaded_at:asc">Oldest first</SelectItem>
            <SelectItem value="name:asc">Name A to Z</SelectItem>
            <SelectItem value="size:desc">Largest first</SelectItem>
            <SelectItem value="type:asc">Type</SelectItem>
          </SelectContent>
        </Select>
        <ToggleGroup type="single" value={effectiveView} onValueChange={(v) => v && setView(v as 'grid' | 'table')} variant="outline" className="ml-auto" aria-label="View">
          <ToggleGroupItem value="grid" aria-label="Grid view"><LayoutGrid /></ToggleGroupItem>
          <ToggleGroupItem value="table" aria-label="Table view"><List /></ToggleGroupItem>
        </ToggleGroup>
      </div>

      {selected.size > 0 && (
        <div className="mb-4 flex items-center gap-3 rounded-xl border bg-accent/60 px-4 py-2.5" role="region" aria-label="Bulk actions">
          <Checkbox checked={allSelected} onCheckedChange={(v) => setSelected(v === true ? new Set(items.map((d) => d.id)) : new Set())} aria-label="Select all on this page" />
          <span className="text-sm font-medium">{selected.size} selected</span>
          <Button variant="destructive" size="sm" className="ml-auto" onClick={() => setToDelete(selectedDocs)}><Trash2 /> Delete</Button>
          <Button variant="ghost" size="sm" onClick={() => setSelected(new Set())}>Clear</Button>
        </div>
      )}

      {list.isError && <ErrorState message={list.error.message} onRetry={() => void list.refetch()} />}

      {list.isLoading && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {Array.from({ length: 8 }).map((_, i) => <div key={i} className="surface overflow-hidden"><Skeleton className="h-36 rounded-none" /><div className="space-y-2 p-4"><Skeleton className="h-4 w-3/4" /><Skeleton className="h-3 w-1/2" /></div></div>)}
        </div>
      )}

      {!list.isLoading && !list.isError && items.length === 0 && (
        filtered ? (
          <EmptyState icon={<FileSearch className="size-6" />} title="No documents match" description="Try a different search term or clear the filters." action={<Button variant="outline" onClick={() => { setSearchText(''); setSp({}, { replace: true }) }}>Clear filters</Button>} />
        ) : (
          <EmptyState title="Your library is empty" description="Uploaded documents appear here with their type, status and extracted fields." action={<Button onClick={() => setUpload(true)}><UploadCloud /> Upload a document</Button>} />
        )
      )}

      {items.length > 0 && effectiveView === 'grid' && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          <AnimatePresence mode="popLayout">
            {items.map((d, i) => (
              <DocumentCard key={d.id} doc={d} index={i} selected={selected.has(d.id)} onSelect={(v) => toggle(d.id, v)} onDelete={(x) => setToDelete([x])} onReprocess={(x) => re.mutate(x.id)} />
            ))}
          </AnimatePresence>
        </div>
      )}

      {items.length > 0 && effectiveView === 'table' && (
        <div className="surface overflow-x-auto">
          <table className="w-full min-w-[760px] text-sm">
            <thead>
              <tr className="border-b text-left">
                <th className="w-10 px-4 py-3"><Checkbox checked={allSelected} onCheckedChange={(v) => setSelected(v === true ? new Set(items.map((d) => d.id)) : new Set())} aria-label="Select all on this page" /></th>
                {['Document', 'Type', 'Status', 'Pages', 'Size', 'OCR conf.', 'Uploaded', ''].map((h) => <th key={h} className="t-label px-3 py-3 text-muted-foreground">{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {items.map((d) => (
                <tr key={d.id} className="border-b last:border-0 hover:bg-muted/40" data-testid="document-row">
                  <td className="px-4 py-2.5"><Checkbox checked={selected.has(d.id)} onCheckedChange={(v) => toggle(d.id, v === true)} aria-label={`Select ${d.original_filename}`} /></td>
                  <td className="max-w-[280px] px-3 py-2.5">
                    <Link to={`/documents/${d.id}`} className="flex items-center gap-3"><Thumb doc={d} className="size-9 shrink-0 rounded-md border" /><span className="truncate font-medium">{d.original_filename}</span></Link>
                  </td>
                  <td className="px-3 py-2.5">{d.status === 'completed' ? <TypeBadge type={d.document_type} /> : <span className="t-meta">-</span>}</td>
                  <td className="px-3 py-2.5"><StatusBadge status={d.status} /></td>
                  <td className="t-num px-3 py-2.5">{d.page_count}</td>
                  <td className="t-num px-3 py-2.5 text-muted-foreground">{formatBytes(d.file_size)}</td>
                  <td className="t-num px-3 py-2.5 text-muted-foreground">{d.ocr_confidence !== null ? percent(d.ocr_confidence / 100) : 'native text'}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-muted-foreground">{formatDate(d.uploaded_at)}</td>
                  <td className="px-3 py-2.5 text-right"><RowMenu doc={d} onDelete={(x) => setToDelete([x])} onReprocess={(x) => re.mutate(x.id)} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {total > PAGE_SIZE && (
        <nav className="mt-6 flex items-center justify-between" aria-label="Pagination">
          <p className="t-meta">{(page - 1) * PAGE_SIZE + 1} - {Math.min(page * PAGE_SIZE, total)} of {total}</p>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => update({ page: String(page - 1) })}><ChevronLeft /> Previous</Button>
            <span className="t-meta t-num px-1">Page {page} of {pages}</span>
            <Button variant="outline" size="sm" disabled={page >= pages} onClick={() => update({ page: String(page + 1) })}>Next <ChevronRight /></Button>
          </div>
        </nav>
      )}
      {list.isFetching && !list.isLoading && <RefreshCw className="fixed bottom-4 left-4 size-4 animate-spin text-muted-foreground" aria-label="Refreshing" />}

      <DeleteDialog
        open={!!toDelete}
        onOpenChange={(v) => !v && setToDelete(null)}
        names={(toDelete ?? []).map((d) => d.original_filename)}
        pending={del.isPending}
        onConfirm={() => toDelete && del.mutate(toDelete.map((d) => d.id), { onSuccess: () => { setToDelete(null); setSelected(new Set()) } })}
      />
    </div>
  )
}
