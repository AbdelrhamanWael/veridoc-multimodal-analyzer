import { Link, useNavigate } from 'react-router'
import { ArrowRight, ArrowUpRight, CheckCircle2, Clock3, FileStack, FolderOpen, Gauge, Loader2, ScanText, Sparkles, UploadCloud, Wand2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { NumberTicker } from '@/components/ui/number-ticker'
import { BorderBeam } from '@/components/ui/border-beam'
import { Spotlight } from '@/components/ui/spotlight'
import { Skeleton } from '@/components/ui/skeleton'
import { CardSkeleton, EmptyState, ErrorState, Stagger, StatusBadge, TypeBadge } from '@/components/app/common'
import { ChartCard, TimeSeries, HBars } from '@/components/app/charts'
import { Thumb } from '@/components/app/DocumentCard'
import { useAnalytics, useDocuments, useOverview, useSettings } from '@/hooks/queries'
import { formatDuration, relativeTime, typeMeta } from '@/lib/format'
import { cn } from '@/lib/utils'
import { useUi } from '@/store/ui'

function StatCard({ label, value, hint, icon: Icon, beam, suffix }: { label: string; value: number | null; hint?: string; icon: typeof FileStack; beam?: boolean; suffix?: string }) {
  return (
    <div className="surface relative overflow-hidden p-5">
      {beam && <BorderBeam size={90} duration={5} colorFrom="#6a4ce2" colorTo="#257de0" />}
      <div className="flex items-start justify-between">
        <p className="t-label text-muted-foreground">{label}</p>
        <span className="flex size-8 items-center justify-center rounded-lg bg-accent text-accent-foreground"><Icon className="size-4" /></span>
      </div>
      <p className="mt-3 text-[2rem] font-semibold leading-none tracking-tight t-num">
        {value === null ? <span className="text-muted-foreground">-</span> : <><NumberTicker value={value} decimalPlaces={suffix === 's' ? 1 : 0} className="text-foreground" />{suffix && <span className="ml-1 text-base font-medium text-muted-foreground">{suffix}</span>}</>}
      </p>
      {hint && <p className="t-meta mt-2">{hint}</p>}
    </div>
  )
}

export default function Overview() {
  const navigate = useNavigate()
  const setUpload = useUi((s) => s.setUploadOpen)
  const ov = useOverview()
  const an = useAnalytics(14)
  const recent = useDocuments({ sort: 'uploaded_at', order: 'desc', page_size: 6 })
  const { data: settings } = useSettings()
  const name = settings?.values.display_name

  if (ov.isError) return <ErrorState message={ov.error.message} onRetry={() => void ov.refetch()} />
  const o = ov.data
  const empty = o && o.total === 0
  const delta = o ? o.uploads_this_week - o.uploads_previous_week : 0
  const types = (an.data?.type_distribution ?? []).map((t) => ({ name: typeMeta(t.type).label, value: t.count }))

  return (
    <div className="space-y-6">
      <Stagger>
        <section className="surface relative overflow-hidden px-6 py-7 sm:px-9 sm:py-9">
          <div className="grid-bg absolute inset-0" aria-hidden />
          <Spotlight className="-top-40 left-0 md:-top-20 md:left-40" fill="oklch(0.62 0.19 270)" />
          <div className="relative z-10 flex flex-wrap items-center justify-between gap-6">
            <div className="max-w-xl">
              <p className="t-label ai-text">Document intelligence</p>
              <h1 className="t-display mt-3">{name && name !== 'Local user' ? `Welcome back, ${name.split(' ')[0]}` : 'Turn documents into answers'}</h1>
              <p className="t-body mt-3 text-muted-foreground">Upload an invoice, form, transcript or certificate. Veridoc reads it, classifies it, extracts the key fields with evidence, and answers questions about it.</p>
              <div className="mt-6 flex flex-wrap gap-2.5">
                <Button size="lg" className="h-10 px-4" onClick={() => setUpload(true)}><UploadCloud /> Upload a document</Button>
                <Button size="lg" variant="outline" className="h-10 px-4" onClick={() => navigate('/documents')}><FolderOpen /> Browse documents</Button>
              </div>
            </div>
            <ul className="hidden gap-3 lg:grid">
              {[{ i: ScanText, t: 'OCR with preprocessing', s: 'Skew, noise, perspective' }, { i: Wand2, t: 'Structured extraction', s: 'Field, page, evidence, confidence' }, { i: Sparkles, t: 'Grounded answers', s: 'Citations or an honest refusal' }].map((f) => (
                <li key={f.t} className="flex items-center gap-3 rounded-xl border bg-card/70 px-4 py-3 backdrop-blur">
                  <span className="flex size-9 items-center justify-center rounded-lg bg-accent text-accent-foreground"><f.i className="size-[18px]" /></span>
                  <span><span className="block text-[13px] font-medium">{f.t}</span><span className="t-meta">{f.s}</span></span>
                </li>
              ))}
            </ul>
          </div>
        </section>
      </Stagger>

      {ov.isLoading && <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <CardSkeleton key={i} rows={2} />)}</div>}

      {empty && (
        <EmptyState
          icon={<FileStack className="size-6" />}
          title="No documents yet"
          description="Upload your first document to see extracted fields, the document viewer and the AI assistant. The repository ships four synthetic samples in sample_documents/."
          action={<Button onClick={() => setUpload(true)}><UploadCloud /> Upload a document</Button>}
        />
      )}

      {o && !empty && (
        <>
          <Stagger delay={0.05} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Documents" value={o.total} icon={FileStack} hint={`${delta >= 0 ? '+' : ''}${delta} versus the week before`} />
            <StatCard label="Processed" value={o.completed} icon={CheckCircle2} hint={o.success_rate !== null ? `${o.success_rate}% success rate` : undefined} />
            <StatCard label="In progress" value={o.processing} icon={Loader2} beam={o.processing > 0} hint={o.failed ? `${o.failed} failed` : 'Queue is clear'} />
            <StatCard label="Avg. processing" value={o.avg_processing_ms ? o.avg_processing_ms / 1000 : null} suffix="s" icon={Gauge} hint={`${o.pages_total} pages processed`} />
          </Stagger>

          <Stagger delay={0.1} className="grid gap-4 lg:grid-cols-5">
            <ChartCard className="lg:col-span-3" title="Uploads" description="Documents added per day, last 14 days" table={{ columns: ['Date', 'Uploads'], rows: (an.data?.uploads_over_time ?? []).map((p) => [p.date, p.uploads]) }}>
              {an.isLoading ? <Skeleton className="h-[220px]" /> : <TimeSeries data={an.data?.uploads_over_time ?? []} />}
            </ChartCard>
            <ChartCard className="lg:col-span-2" title="Document types" description="Uploaded in the last 14 days, classified by rules plus embedding similarity" table={{ columns: ['Type', 'Documents'], rows: types.map((t) => [t.name, t.value]) }}>
              {an.isLoading ? <Skeleton className="h-[220px]" /> : types.length === 0 ? <p className="t-meta py-16 text-center">No classified documents yet</p> : <HBars data={types} nameKey="name" valueKey="value" color="var(--chart-1)" />}
            </ChartCard>
          </Stagger>

          <Stagger delay={0.15}>
            <section className="surface">
              <div className="flex items-center justify-between px-5 pb-2 pt-5">
                <h2 className="t-h2">Recent documents</h2>
                <Button variant="ghost" size="sm" asChild><Link to="/documents">View all <ArrowRight /></Link></Button>
              </div>
              <ul className="divide-y">
                {(recent.data?.items ?? []).map((d) => (
                  <li key={d.id}>
                    <Link to={`/documents/${d.id}`} className="group flex items-center gap-4 px-5 py-3 transition-colors hover:bg-muted/50">
                      <Thumb doc={d} className="size-11 shrink-0 rounded-lg border" />
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium">{d.original_filename}</p>
                        <p className="t-meta flex items-center gap-1.5"><Clock3 className="size-3" /> {relativeTime(d.uploaded_at)}{d.processing_ms ? ` - processed in ${formatDuration(d.processing_ms)}` : ''}</p>
                      </div>
                      <span className="hidden sm:block">{d.status === 'completed' ? <TypeBadge type={d.document_type} /> : <StatusBadge status={d.status} />}</span>
                      <ArrowUpRight className={cn('size-4 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100')} />
                    </Link>
                  </li>
                ))}
                {recent.isLoading && [0, 1, 2].map((i) => <li key={i} className="flex items-center gap-4 px-5 py-3"><Skeleton className="size-11" /><Skeleton className="h-4 w-1/3" /></li>)}
              </ul>
            </section>
          </Stagger>
        </>
      )}
    </div>
  )
}
