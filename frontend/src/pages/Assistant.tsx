import { useEffect } from 'react'
import { useNavigate, useParams } from 'react-router'
import { ArrowUpRight, FileText, Sparkles } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { EmptyState, ErrorState, PageHeader, TypeBadge } from '@/components/app/common'
import { ChatPanel } from '@/components/app/ChatPanel'
import { useDocument, useDocuments, useFields } from '@/hooks/queries'
import { stageJump } from '@/store/ui'
import { useUi } from '@/store/ui'
import type { Evidence } from '@/types/api'

export default function Assistant() {
  const { id } = useParams()
  const navigate = useNavigate()
  const setUpload = useUi((s) => s.setUploadOpen)
  const list = useDocuments({ status: 'completed', sort: 'uploaded_at', order: 'desc', page_size: 100 })
  const docs = list.data?.items ?? []
  const current = id ?? docs[0]?.id
  const doc = useDocument(current)
  const fields = useFields(current)

  useEffect(() => {
    if (!id && docs[0]) navigate(`/assistant/${docs[0].id}`, { replace: true })
  }, [id, docs, navigate])

  const cite = (e: Evidence) => {
    if (!current) return
    stageJump(current, { id: `ev-${e.page}`, label: `Page ${e.page}`, boxes: e.boxes ?? [], tone: 'evidence' })
    navigate(`/documents/${current}`)
  }

  if (list.isError) return <ErrorState message={list.error.message} onRetry={() => void list.refetch()} />
  if (list.data && docs.length === 0) {
    return (
      <div>
        <PageHeader title="AI assistant" description="Ask questions about a processed document." />
        <EmptyState icon={<Sparkles className="size-6" />} title="No processed documents yet" description="Upload a document first. Once it is processed you can ask questions here, with answers that cite the page." action={<Button onClick={() => setUpload(true)}>Upload a document</Button>} />
      </div>
    )
  }
  const core = (fields.data ?? []).filter((f) => f.group === 'core' && f.value).slice(0, 6)

  return (
    <div>
      <PageHeader title="AI assistant" description="Answers come only from the selected document. Every answer cites the page it was found on, or says it could not find one."
        actions={
          <Select value={current ?? ''} onValueChange={(v) => navigate(`/assistant/${v}`)}>
            <SelectTrigger className="h-9 w-[280px]" aria-label="Choose document"><SelectValue placeholder="Choose a document" /></SelectTrigger>
            <SelectContent>{docs.map((d) => <SelectItem key={d.id} value={d.id}>{d.original_filename}</SelectItem>)}</SelectContent>
          </Select>
        } />
      <div className="grid gap-5 lg:grid-cols-[1fr_320px]">
        <div className="surface h-[calc(100dvh-14rem)] min-h-[460px] overflow-hidden">
          {current && <ChatPanel key={current} docId={current} onCite={cite} />}
        </div>
        <aside className="space-y-4">
          <div className="surface p-4">
            <div className="mb-3 flex items-center gap-2"><FileText className="size-4 text-muted-foreground" /><p className="truncate text-sm font-medium">{doc.data?.original_filename ?? '...'}</p></div>
            {doc.data && <TypeBadge type={doc.data.document_type} />}
            {doc.data?.summary && <p className="t-body mt-3 leading-relaxed text-muted-foreground">{doc.data.summary}</p>}
            <Button variant="outline" size="sm" className="mt-4 w-full" onClick={() => current && navigate(`/documents/${current}`)}>Open in workspace <ArrowUpRight /></Button>
          </div>
          {core.length > 0 && (
            <div className="surface p-4">
              <p className="t-label mb-3 text-muted-foreground">Key facts</p>
              <dl className="space-y-2.5">{core.map((f) => <div key={f.id}><dt className="t-meta">{f.label}</dt><dd className="break-words text-sm font-medium">{f.value}</dd></div>)}</dl>
            </div>
          )}
        </aside>
      </div>
    </div>
  )
}
