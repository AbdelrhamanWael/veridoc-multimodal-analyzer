import { useEffect } from 'react'
import { useForm, Controller } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Cpu, Loader2, Monitor, Moon, RotateCcw, Sun } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Slider } from '@/components/ui/slider'
import { Switch } from '@/components/ui/switch'
import { Skeleton } from '@/components/ui/skeleton'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ErrorState, PageHeader } from '@/components/app/common'
import { qk, useModels, useSettings, useSystemInfo, useUpdateSettings } from '@/hooks/queries'
import { api } from '@/lib/api'
import { formatBytes } from '@/lib/format'
import { cn } from '@/lib/utils'
import { useUi, type Theme } from '@/store/ui'
import type { SettingsValues } from '@/types/api'

const schema = z.object({
  display_name: z.string().trim().min(1, 'Enter a name').max(60, 'At most 60 characters'),
  default_view: z.enum(['grid', 'table']),
  show_ocr_boxes: z.boolean(),
  preprocessing: z.enum(['auto', 'off']),
  ocr_psm: z.union([z.literal(3), z.literal(4), z.literal(6)]),
  qa_field_fallback: z.boolean(),
  retrieval_min_similarity: z.number().min(0).max(0.9),
  qa_min_score: z.number().min(0).max(0.9),
})

function Row({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-4 border-b py-4 last:border-0">
      <div className="min-w-0 max-w-md"><p className="text-sm font-medium">{title}</p>{hint && <p className="t-meta mt-0.5">{hint}</p>}</div>
      <div className="shrink-0">{children}</div>
    </div>
  )
}

function SettingsForm({ values, defaults }: { values: SettingsValues; defaults: SettingsValues }) {
  const update = useUpdateSettings()
  const qc = useQueryClient()
  const reset = useMutation({
    mutationFn: api.system.resetSettings,
    onSuccess: (r) => { qc.setQueryData(qk.settings, r); toast.success('Settings restored to defaults') },
  })
  const { register, handleSubmit, control, reset: resetForm, watch, formState: { errors, isDirty } } = useForm<SettingsValues>({ resolver: zodResolver(schema) as never, defaultValues: values })
  useEffect(() => resetForm(values), [values, resetForm])
  const rs = watch('retrieval_min_similarity')
  const qs = watch('qa_min_score')

  return (
    <form onSubmit={handleSubmit((v) => update.mutate(v))}>
      <TabsContent value="general" className="surface px-5">
        <Row title="Display name" hint="Shown in the profile menu and the welcome message."><div><Input className="h-9 w-56" aria-label="Display name" {...register('display_name')} />{errors.display_name && <p className="mt-1 text-xs text-destructive">{errors.display_name.message}</p>}</div></Row>
        <Row title="Default documents view" hint="How the documents page opens."><Controller control={control} name="default_view" render={({ field }) => (
          <Select value={field.value} onValueChange={field.onChange}><SelectTrigger className="h-9 w-40" aria-label="Default view"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="grid">Grid</SelectItem><SelectItem value="table">Table</SelectItem></SelectContent></Select>)} /></Row>
        <Row title="Show OCR word boxes by default" hint="Overlay recognized words on the document, colored by confidence."><Controller control={control} name="show_ocr_boxes" render={({ field }) => <Switch checked={field.value} onCheckedChange={field.onChange} aria-label="Show OCR boxes" />} /></Row>
      </TabsContent>
      <TabsContent value="processing" className="surface px-5">
        <Row title="Image preprocessing" hint="Automatic applies deskew, denoise, contrast, perspective and rotation correction only when an image needs it. Takes effect for documents processed from now on."><Controller control={control} name="preprocessing" render={({ field }) => (
          <Select value={field.value} onValueChange={field.onChange}><SelectTrigger className="h-9 w-40" aria-label="Preprocessing"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="auto">Automatic</SelectItem><SelectItem value="off">Off</SelectItem></SelectContent></Select>)} /></Row>
        <Row title="OCR page layout mode" hint="Tesseract page segmentation. Automatic works for most documents; single block suits forms and receipts."><Controller control={control} name="ocr_psm" render={({ field }) => (
          <Select value={String(field.value)} onValueChange={(v) => field.onChange(Number(v))}><SelectTrigger className="h-9 w-52" aria-label="OCR mode"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="3">Automatic (3)</SelectItem><SelectItem value="4">Single column (4)</SelectItem><SelectItem value="6">Single block (6)</SelectItem></SelectContent></Select>)} /></Row>
        <Row title="Transformer QA fallback for extraction" hint="When a rule finds nothing for a field, ask the QA model and accept only a short, confident span."><Controller control={control} name="qa_field_fallback" render={({ field }) => <Switch checked={field.value} onCheckedChange={field.onChange} aria-label="QA fallback" />} /></Row>
      </TabsContent>
      <TabsContent value="assistant" className="surface px-5">
        <Row title="Retrieval similarity threshold" hint="A question needs a passage at least this similar, otherwise the assistant declines to answer. Higher is stricter."><div className="flex w-64 items-center gap-3"><Controller control={control} name="retrieval_min_similarity" render={({ field }) => <Slider min={0} max={0.6} step={0.01} value={[field.value]} onValueChange={(v) => field.onChange(v[0])} aria-label="Retrieval threshold" />} /><span className="t-num w-10 text-right text-sm">{rs?.toFixed(2)}</span></div></Row>
        <Row title="Answer span score threshold" hint="Minimum model probability for an extractive answer. Evaluation showed this score separates answerable questions poorly on its own, so keep it low."><div className="flex w-64 items-center gap-3"><Controller control={control} name="qa_min_score" render={({ field }) => <Slider min={0} max={0.6} step={0.01} value={[field.value]} onValueChange={(v) => field.onChange(v[0])} aria-label="Span score threshold" />} /><span className="t-num w-10 text-right text-sm">{qs?.toFixed(2)}</span></div></Row>
        <p className="t-meta pb-4">Defaults: retrieval {defaults.retrieval_min_similarity}, span score {defaults.qa_min_score}.</p>
      </TabsContent>
      <div className="mt-5 flex items-center gap-2" role="group" aria-label="Settings actions">
        <Button type="submit" disabled={!isDirty || update.isPending}>{update.isPending && <Loader2 className="animate-spin" />} Save changes</Button>
        <Button type="button" variant="ghost" disabled={reset.isPending} onClick={() => reset.mutate()}><RotateCcw /> Restore defaults</Button>
      </div>
    </form>
  )
}

function Appearance() {
  const theme = useUi((s) => s.theme)
  const setTheme = useUi((s) => s.setTheme)
  const opts: { v: Theme; label: string; icon: typeof Sun; desc: string }[] = [
    { v: 'light', label: 'Light', icon: Sun, desc: 'Bright surfaces' },
    { v: 'dark', label: 'Dark', icon: Moon, desc: 'Low light' },
    { v: 'system', label: 'System', icon: Monitor, desc: 'Follow the OS' },
  ]
  return (
    <div className="surface p-5">
      <p className="text-sm font-medium">Theme</p>
      <p className="t-meta mt-0.5">Stored in this browser.</p>
      <div className="mt-4 grid gap-3 sm:grid-cols-3" role="radiogroup" aria-label="Theme">
        {opts.map((o) => (
          <button key={o.v} type="button" role="radio" aria-checked={theme === o.v} onClick={() => setTheme(o.v)}
            className={cn('flex items-center gap-3 rounded-xl border p-4 text-left transition-all', theme === o.v ? 'border-primary bg-accent shadow-[0_0_0_3px_color-mix(in_oklch,var(--primary)_14%,transparent)]' : 'hover:border-ring/50')}>
            <span className="flex size-9 items-center justify-center rounded-lg bg-background"><o.icon className="size-[18px]" /></span>
            <span><span className="block text-sm font-medium">{o.label}</span><span className="t-meta">{o.desc}</span></span>
          </button>
        ))}
      </div>
    </div>
  )
}

function Models() {
  const { data, isLoading } = useModels()
  const qc = useQueryClient()
  const warm = useMutation({
    mutationFn: (k: string) => api.system.warmup(k),
    onSuccess: (m) => { void qc.invalidateQueries({ queryKey: qk.models }); toast.success(`${m.name} ready`, { description: m.load_seconds ? `Loaded in ${m.load_seconds.toFixed(1)} s` : undefined }) },
    onError: (e: Error) => toast.error('Could not load the model', { description: e.message }),
  })
  return (
    <div className="surface divide-y">
      {isLoading && <div className="space-y-3 p-5"><Skeleton className="h-12" /><Skeleton className="h-12" /></div>}
      {(data ?? []).map((m) => (
        <div key={m.key} className="flex flex-wrap items-center gap-4 p-5" data-testid="model-row">
          <span className="flex size-10 items-center justify-center rounded-xl bg-accent text-accent-foreground"><Cpu className="size-5" /></span>
          <div className="min-w-0 flex-1">
            <p className="break-all text-sm font-medium">{m.name}</p>
            <p className="t-meta">{m.task}{m.device ? ` - ${m.device}` : ''}{m.load_seconds ? ` - loaded in ${m.load_seconds.toFixed(1)} s` : ''}</p>
            {m.error && <p className="mt-1 text-xs text-destructive">{m.error}</p>}
          </div>
          <span className={cn('rounded-full px-2.5 py-1 text-xs font-medium', m.error ? 'bg-danger-soft text-destructive' : m.loaded ? 'bg-success-soft text-success' : 'bg-muted text-muted-foreground')}>{m.error ? 'Error' : m.loaded ? 'Loaded' : 'Not loaded yet'}</span>
          {!m.loaded && m.key !== 'ocr' && <Button size="sm" variant="outline" disabled={warm.isPending && warm.variables === m.key} onClick={() => warm.mutate(m.key)}>{warm.isPending && warm.variables === m.key && <Loader2 className="animate-spin" />} Load now</Button>}
        </div>
      ))}
      <p className="t-meta p-5">Models are loaded on first use and cached on disk. Nothing is sent to an external service.</p>
    </div>
  )
}

function About() {
  const { data } = useSystemInfo()
  if (!data) return <Skeleton className="h-64" />
  const s = data.storage
  const total = s.uploads_bytes + s.processed_bytes + s.vectors_bytes + s.database_bytes
  const rows: [string, string][] = [
    ['Application', `${data.app} ${data.version}`], ['Python', data.python], ['Platform', data.platform], ['Database', data.database], ['Data folder', data.data_dir],
    ['Accepted files', data.limits.accepted_types.join(', ')], ['Upload limit', `${data.limits.max_upload_mb} MB, up to ${data.limits.max_pdf_pages} PDF pages`], ['Worker threads', String(data.worker.threads)],
  ]
  return (
    <div className="space-y-4">
      <div className="surface p-5">
        <p className="text-sm font-medium">Storage</p>
        <p className="t-meta mt-0.5">{s.documents} documents, {formatBytes(total)} used, {formatBytes(s.disk_free_bytes)} free on disk</p>
        <div className="mt-4 flex h-2.5 overflow-hidden rounded-full bg-muted" role="img" aria-label="Storage breakdown">
          {[['Uploads', s.uploads_bytes, 'var(--chart-1)'], ['Processed images', s.processed_bytes, 'var(--chart-2)'], ['Search index', s.vectors_bytes, 'var(--chart-3)'], ['Database', s.database_bytes, 'var(--chart-4)']].map(([n, v, c]) => (
            <span key={n as string} className="h-full border-r-2 border-card last:border-0" style={{ width: `${total ? ((v as number) / total) * 100 : 0}%`, background: c as string }} title={`${n}: ${formatBytes(v as number)}`} />
          ))}
        </div>
        <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1.5 text-xs text-muted-foreground">
          {[['Uploads', s.uploads_bytes, 'var(--chart-1)'], ['Processed images', s.processed_bytes, 'var(--chart-2)'], ['Search index', s.vectors_bytes, 'var(--chart-3)'], ['Database', s.database_bytes, 'var(--chart-4)']].map(([n, v, c]) => (
            <li key={n as string} className="flex items-center gap-1.5"><span className="size-2.5 rounded-[3px]" style={{ background: c as string }} />{n as string} <b className="t-num text-foreground">{formatBytes(v as number)}</b></li>
          ))}
        </ul>
      </div>
      <dl className="surface divide-y px-5">{rows.map(([k, v]) => <div key={k} className="flex flex-wrap justify-between gap-3 py-3 text-sm"><dt className="text-muted-foreground">{k}</dt><dd className="break-all text-right font-medium">{v}</dd></div>)}</dl>
    </div>
  )
}

export default function SettingsPage() {
  const { data, isLoading, isError, error, refetch } = useSettings()
  return (
    <div>
      <PageHeader title="Settings" description="Preferences are stored in the local database. Processing options apply to documents processed from now on." />
      {isError && <ErrorState message={error.message} onRetry={() => void refetch()} />}
      {isLoading && <Skeleton className="h-72" />}
      {data && (
        <Tabs defaultValue="general" className="gap-4">
          <TabsList className="h-auto flex-wrap justify-start">
            {[['general', 'General'], ['appearance', 'Appearance'], ['processing', 'Processing'], ['assistant', 'Assistant'], ['models', 'Models'], ['about', 'Storage and about']].map(([v, l]) => <TabsTrigger key={v} value={v}>{l}</TabsTrigger>)}
          </TabsList>
          <SettingsForm values={data.values} defaults={data.defaults} />
          <TabsContent value="appearance"><Appearance /></TabsContent>
          <TabsContent value="models"><Models /></TabsContent>
          <TabsContent value="about"><About /></TabsContent>
        </Tabs>
      )}
    </div>
  )
}
