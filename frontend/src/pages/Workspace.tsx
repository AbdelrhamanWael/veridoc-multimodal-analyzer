import { useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams } from 'react-router'
import { ArrowLeft, Download, FileQuestion, RefreshCw, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from '@/components/ui/resizable'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Skeleton } from '@/components/ui/skeleton'
import { ErrorState, StatusBadge, TypeBadge } from '@/components/app/common'
import { StageStrip } from '@/components/app/Stages'
import { DocumentViewer } from '@/components/app/DocumentViewer'
import { DataPanel } from '@/components/app/DataPanel'
import { ChatPanel } from '@/components/app/ChatPanel'
import { DeleteDialog } from '@/components/app/DeleteDialog'
import { qk, useDeleteDocuments, useDocument, useReprocess, useStatus } from '@/hooks/queries'
import { useMediaQuery } from '@/hooks/useMediaQuery'
import { api, ApiError } from '@/lib/api'
import { useWorkspace } from '@/store/ui'
import type { DocDetail, Evidence } from '@/types/api'

function ProcessingCard({ doc }: { doc: DocDetail }) {
  const { data } = useStatus(doc.id)
  return (
    <div className="flex h-full items-center justify-center p-6">
      <div className="surface w-full max-w-lg p-7 text-center">
        <h2 className="t-h2">Processing {doc.original_filename}</h2>
        <p className="t-meta mt-1">This page updates automatically when processing finishes.</p>
        <div className="mt-6">{data ? <StageStrip stages={data.stages} /> : <Skeleton className="h-16" />}</div>
      </div>
    </div>
  )
}

export default function Workspace() {
  const { id } = useParams()
  const navigate = useNavigate()
  const desktop = useMediaQuery('(min-width: 1024px)')
  const doc = useDocument(id)
  const del = useDeleteDocuments()
  const re = useReprocess()
  const [confirm, setConfirm] = useState(false)
  const qc = useQueryClient()
  const deletedId = useRef<string | null>(null)
  // after a delete, forget the document's cache entry once this page is gone (see useDeleteDocuments)
  useEffect(() => () => { if (deletedId.current) qc.removeQueries({ queryKey: qk.doc(deletedId.current) }) }, [qc])
  const [tab, setTab] = useState('document')
  const { jumpTo, reset, documentId } = useWorkspace()

  useEffect(() => {
    if (id && documentId !== id) reset(id)
  }, [id, documentId, reset])

  const cite = (e: Evidence) => {
    if (e.boxes?.length) jumpTo({ id: `ev-${e.page}-${e.field_name ?? e.text.slice(0, 12)}`, label: `Page ${e.page}`, boxes: e.boxes, tone: 'evidence' })
    else useWorkspace.getState().setPage(e.page)
    setTab('document')
  }

  if (doc.isLoading) return <div className="grid h-full gap-4 p-4 lg:grid-cols-3"><Skeleton className="h-full" /><Skeleton className="h-full" /><Skeleton className="h-full" /></div>
  if (doc.isError) {
    const notFound = doc.error instanceof ApiError && doc.error.status === 404
    return (
      <div className="mx-auto max-w-lg p-8">
        {notFound ? (
          <div className="surface flex flex-col items-center p-10 text-center">
            <FileQuestion className="mb-3 size-10 text-muted-foreground" />
            <h2 className="t-h2">Document not found</h2>
            <p className="t-meta mt-1">It may have been deleted.</p>
            <Button className="mt-5" onClick={() => navigate('/documents')}>Back to documents</Button>
          </div>
        ) : <ErrorState message={doc.error.message} onRetry={() => void doc.refetch()} />}
      </div>
    )
  }
  const d = doc.data!
  const ready = d.status === 'completed'

  const header = (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b bg-card px-4 py-2.5">
      <Button variant="ghost" size="icon-sm" asChild aria-label="Back to documents"><Link to="/documents"><ArrowLeft /></Link></Button>
      <div className="min-w-0 flex-1">
        <h1 className="truncate text-sm font-semibold" title={d.original_filename} data-testid="doc-title">{d.original_filename}</h1>
        <p className="t-meta">{d.page_count} {d.page_count === 1 ? 'page' : 'pages'}{d.processing_ms ? ` - processed in ${(d.processing_ms / 1000).toFixed(1)} s` : ''}</p>
      </div>
      {ready ? <TypeBadge type={d.document_type} /> : <StatusBadge status={d.status} />}
      <div className="flex items-center gap-1">
        <Button variant="ghost" size="sm" asChild><a href={api.documents.fileUrl(d.id)} download={d.original_filename}><Download /> <span className="hidden sm:inline">Download</span></a></Button>
        <Button variant="ghost" size="sm" disabled={d.status === 'processing' || d.status === 'uploaded' || re.isPending} onClick={() => re.mutate(d.id)}><RefreshCw /> <span className="hidden sm:inline">Reprocess</span></Button>
        <Button variant="ghost" size="sm" className="text-destructive hover:text-destructive" onClick={() => setConfirm(true)}><Trash2 /> <span className="hidden sm:inline">Delete</span></Button>
      </div>
    </div>
  )

  let body
  if (d.status === 'uploaded' || d.status === 'processing') body = <ProcessingCard doc={d} />
  else if (d.status === 'failed') {
    body = (
      <div className="mx-auto max-w-lg p-8">
        <ErrorState title="Processing failed" message={d.error_message ?? 'The document could not be processed.'} onRetry={() => re.mutate(d.id)} />
      </div>
    )
  } else if (desktop) {
    body = (
      <ResizablePanelGroup orientation="horizontal" className="h-full">
        <ResizablePanel defaultSize="44%" minSize="28%"><DocumentViewer doc={d} /></ResizablePanel>
        <ResizableHandle withHandle />
        <ResizablePanel defaultSize="30%" minSize="22%"><div className="h-full overflow-y-auto bg-background"><DataPanel doc={d} /></div></ResizablePanel>
        <ResizableHandle withHandle />
        <ResizablePanel defaultSize="26%" minSize="22%"><ChatPanel docId={d.id} onCite={cite} compact className="bg-background" /></ResizablePanel>
      </ResizablePanelGroup>
    )
  } else {
    body = (
      <Tabs value={tab} onValueChange={setTab} className="flex h-full min-h-0 flex-col gap-0">
        <TabsList className="mx-3 mt-2 grid w-[calc(100%-1.5rem)] grid-cols-3">
          <TabsTrigger value="document">Document</TabsTrigger>
          <TabsTrigger value="data">Data</TabsTrigger>
          <TabsTrigger value="assistant">Assistant</TabsTrigger>
        </TabsList>
        <TabsContent value="document" className="min-h-0 flex-1"><DocumentViewer doc={d} /></TabsContent>
        <TabsContent value="data" className="min-h-0 flex-1 overflow-y-auto"><DataPanel doc={d} /></TabsContent>
        <TabsContent value="assistant" className="min-h-0 flex-1"><ChatPanel docId={d.id} onCite={cite} /></TabsContent>
      </Tabs>
    )
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      {header}
      <div className="min-h-0 flex-1">{body}</div>
      <DeleteDialog open={confirm} onOpenChange={setConfirm} names={[d.original_filename]} pending={del.isPending}
        onConfirm={() => del.mutate([d.id], { onSuccess: () => { deletedId.current = d.id; setConfirm(false); navigate('/documents', { replace: true }) } })} />
    </div>
  )
}
