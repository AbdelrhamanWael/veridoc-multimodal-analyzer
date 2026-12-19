import { useEffect, useState } from 'react'
import { useDropzone, type FileRejection } from 'react-dropzone'
import { useNavigate } from 'react-router'
import { AlertCircle, ArrowRight, FileImage, FileText, Loader2, RotateCw, UploadCloud, X } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { useStatus, useInvalidateAll, useSystemInfo } from '@/hooks/queries'
import { formatBytes } from '@/lib/format'
import { StageStrip } from '@/components/app/Stages'
import { cn } from '@/lib/utils'
import { useUi } from '@/store/ui'
import { useUploads, type UploadItem } from '@/store/uploads'

const ACCEPT = { 'application/pdf': ['.pdf'], 'image/png': ['.png'], 'image/jpeg': ['.jpg', '.jpeg'] }

function UploadRow({ item }: { item: UploadItem }) {
  const navigate = useNavigate()
  const setOpen = useUi((s) => s.setUploadOpen)
  const { remove, retry, markDone } = useUploads()
  const invalidate = useInvalidateAll()
  const polling = item.state === 'processing'
  const { data: st } = useStatus(item.documentId, polling)

  useEffect(() => {
    if (!polling || !st) return
    if (st.status === 'completed') {
      markDone(item.key, null)
      invalidate()
    } else if (st.status === 'failed') {
      markDone(item.key, st.error_message ?? 'Processing failed')
      invalidate()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [st?.status])

  const isPdf = item.file.type === 'application/pdf'
  const Icon = isPdf ? FileText : FileImage
  const stages = st?.stages ?? []

  return (
    <motion.li layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, height: 0 }} className="rounded-xl border bg-card p-3.5" data-testid="upload-row">
      <div className="flex items-start gap-3">
        <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-accent text-accent-foreground"><Icon className="size-[18px]" /></div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <p className="truncate text-sm font-medium">{item.file.name}</p>
            <span className="t-meta shrink-0">{formatBytes(item.file.size)}</span>
          </div>
          {item.state === 'uploading' && (
            <div className="mt-2 flex items-center gap-3">
              <Progress value={item.progress * 100} className="h-1.5 flex-1" />
              <span className="t-meta t-num w-9 text-right">{Math.round(item.progress * 100)}%</span>
            </div>
          )}
          {item.state === 'queued' && <p className="t-meta mt-1">Waiting to upload</p>}
          {item.state === 'failed' && (
            <p className="mt-1 flex items-start gap-1.5 text-xs text-destructive"><AlertCircle className="mt-px size-3.5 shrink-0" /> {item.error}</p>
          )}
          {(item.state === 'processing' || item.state === 'done') && stages.length > 0 && (
            <StageStrip stages={stages} className="mt-3" />
          )}
          {item.state === 'processing' && stages.length === 0 && <p className="t-meta mt-1 flex items-center gap-1.5"><Loader2 className="size-3 animate-spin" /> Starting</p>}
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {item.state === 'failed' && !item.documentId && <Button size="icon-sm" variant="ghost" aria-label="Retry upload" onClick={() => retry(item.key)}><RotateCw /></Button>}
          {item.state === 'done' && item.documentId && (
            <Button size="sm" onClick={() => { setOpen(false); navigate(`/documents/${item.documentId}`) }}>Open <ArrowRight /></Button>
          )}
          {item.state === 'failed' && item.documentId && (
            <Button size="sm" variant="outline" onClick={() => { setOpen(false); navigate(`/documents/${item.documentId}`) }}>Details</Button>
          )}
          <Button size="icon-sm" variant="ghost" aria-label="Remove from list" onClick={() => remove(item.key)}><X /></Button>
        </div>
      </div>
    </motion.li>
  )
}

export function UploadDialog() {
  const open = useUi((s) => s.uploadOpen)
  const setOpen = useUi((s) => s.setUploadOpen)
  const { items, add, clearFinished } = useUploads()
  const { data: info } = useSystemInfo()
  const [rejections, setRejections] = useState<string[]>([])
  const maxMb = info?.limits.max_upload_mb ?? 25

  const onDrop = (accepted: File[], rejected: FileRejection[]) => {
    setRejections(
      rejected.map((r) => {
        const code = r.errors[0]?.code
        const why = code === 'file-too-large' ? `larger than ${maxMb} MB` : code === 'file-invalid-type' ? 'not a PDF, PNG or JPG file' : r.errors[0]?.message
        return `${r.file.name}: ${why}`
      }),
    )
    if (accepted.length) add(accepted)
  }
  const { getRootProps, getInputProps, isDragActive, open: browse } = useDropzone({ onDrop, accept: ACCEPT, maxSize: maxMb * 1024 * 1024, noClick: true, multiple: true })
  const finished = items.filter((i) => i.state === 'done' || i.state === 'failed').length

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent className="flex max-h-[88dvh] flex-col gap-0 p-0 sm:max-w-2xl">
        <DialogHeader className="px-6 pb-3 pt-6">
          <DialogTitle className="t-h2">Upload documents</DialogTitle>
          <DialogDescription>PDF, PNG or JPG up to {maxMb} MB. Each file is validated, then processed through five real stages.</DialogDescription>
        </DialogHeader>
        <div className="space-y-4 overflow-y-auto px-6 pb-6">
          <div
            {...getRootProps()}
            data-testid="dropzone"
            className={cn(
              'relative flex flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-9 text-center transition-all',
              isDragActive ? 'scale-[1.01] border-primary bg-accent' : 'border-border bg-muted/40 hover:border-ring/60',
            )}
          >
            <input {...getInputProps()} data-testid="file-input" />
            <motion.div animate={{ y: isDragActive ? -4 : 0 }} className="ai-gradient mb-3 flex size-12 items-center justify-center rounded-2xl text-white shadow-md">
              <UploadCloud className="size-6" />
            </motion.div>
            <p className="text-sm font-medium">{isDragActive ? 'Drop to upload' : 'Drag and drop files here'}</p>
            <p className="t-meta mt-1">or</p>
            <Button variant="outline" size="sm" className="mt-2" onClick={browse}>Choose files</Button>
          </div>

          {rejections.length > 0 && (
            <div role="alert" className="rounded-xl border border-destructive/30 bg-danger-soft/60 px-4 py-3 text-xs text-destructive">
              <p className="mb-1 font-medium">Some files were not added</p>
              <ul className="list-inside list-disc">{rejections.map((r) => <li key={r}>{r}</li>)}</ul>
            </div>
          )}

          {items.length > 0 && (
            <div>
              <div className="mb-2 flex items-center justify-between">
                <p className="t-label text-muted-foreground">{items.length} file{items.length > 1 ? 's' : ''}</p>
                {finished > 0 && <Button variant="ghost" size="xs" onClick={clearFinished}>Clear finished</Button>}
              </div>
              <ul className="space-y-2.5"><AnimatePresence initial={false}>{items.map((i) => <UploadRow key={i.key} item={i} />)}</AnimatePresence></ul>
            </div>
          )}
        </div>
      </DialogContent>
    </Dialog>
  )
}
