import { useState } from 'react'
import { CheckCircle2, CircleAlert, Clock3 } from 'lucide-react'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { Skeleton } from '@/components/ui/skeleton'
import { ErrorState, PageHeader, Stagger } from '@/components/app/common'
import { ChartCard, Columns, Donut, HBars, Legend, TimeSeries } from '@/components/app/charts'
import { useAnalytics } from '@/hooks/queries'
import { formatBytes, formatDuration, typeMeta } from '@/lib/format'

const STAGE_NAMES: Record<string, string> = { preprocessing: 'Preprocessing', ocr: 'Text recognition', classification: 'Classification', extraction: 'Extraction', indexing: 'Indexing' }

function Tile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="surface p-4">
      <p className="t-label text-muted-foreground">{label}</p>
      <p className="mt-2 text-2xl font-semibold t-num">{value}</p>
      {sub && <p className="t-meta mt-1">{sub}</p>}
    </div>
  )
}

export default function AnalyticsPage() {
  const [days, setDays] = useState('14')
  const q = useAnalytics(Number(days))
  if (q.isError) return <ErrorState message={q.error.message} onRetry={() => void q.refetch()} />
  const a = q.data
  const t = a?.totals
  const answered = a?.assistant.answered ?? 0
  const abstained = a?.assistant.abstained ?? 0
  const noData = t && t.total === 0

  return (
    <div>
      <PageHeader title="Analytics" description="Everything here is computed from the documents and questions stored in this workspace."
        actions={<ToggleGroup type="single" value={days} onValueChange={(v) => v && setDays(v)} variant="outline" aria-label="Time range"><ToggleGroupItem value="7">7 days</ToggleGroupItem><ToggleGroupItem value="14">14 days</ToggleGroupItem><ToggleGroupItem value="30">30 days</ToggleGroupItem></ToggleGroup>} />
      {q.isLoading && <div className="grid gap-4 md:grid-cols-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-72" />)}</div>}
      {noData && <p className="surface p-10 text-center text-sm text-muted-foreground">No data yet. Upload and process a document to populate these charts.</p>}
      {a && t && !noData && (
        <div className="space-y-4">
          <Stagger className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Tile label="Documents" value={String(t.total)} sub={`${t.pages_total} pages, ${formatBytes(t.storage_bytes)}`} />
            <Tile label="Success rate" value={t.success_rate !== null ? `${t.success_rate}%` : '-'} sub={`${t.failed} failed`} />
            <Tile label="Avg. processing" value={formatDuration(t.avg_processing_ms)} sub="per document" />
            <Tile label="Questions asked" value={String(answered + abstained)} sub={`${abstained} could not be answered`} />
          </Stagger>

          <Stagger delay={0.05} className="grid gap-4 lg:grid-cols-2">
            <ChartCard title="Uploads over time" description={`Documents added per day, last ${days} days`} table={{ columns: ['Date', 'Uploads'], rows: a.uploads_over_time.map((p) => [p.date, p.uploads]) }}>
              <TimeSeries data={a.uploads_over_time} />
            </ChartCard>
            <ChartCard title="Document type distribution" description="Automatic classification" table={{ columns: ['Type', 'Documents'], rows: a.type_distribution.map((x) => [x.type, x.count]) }}>
              <HBars data={a.type_distribution.map((x) => ({ name: typeMeta(x.type).label, value: x.count }))} nameKey="name" valueKey="value" />
            </ChartCard>
            <ChartCard title="Average time per stage" description="Where processing time goes" table={{ columns: ['Stage', 'Milliseconds'], rows: a.stage_durations.map((s) => [s.stage, s.avg_ms]) }}>
              <HBars data={a.stage_durations.map((s) => ({ name: STAGE_NAMES[s.stage] ?? s.stage, value: Math.round(s.avg_ms / 100) / 10 }))} nameKey="name" valueKey="value" unit=" s" color="var(--chart-2)" />
            </ChartCard>
            <ChartCard title="OCR confidence" description="Mean recognition confidence per scanned document" table={{ columns: ['Range', 'Documents'], rows: a.ocr_confidence_distribution.map((x) => [x.range, x.documents]) }}>
              {a.ocr_confidence_distribution.every((x) => x.documents === 0) ? <p className="t-meta py-16 text-center">No scanned documents yet. PDFs with a text layer skip OCR.</p> : <Columns data={a.ocr_confidence_distribution} xKey="range" yKey="documents" />}
            </ChartCard>
            <ChartCard title="Processing status" description="Outcome of every upload"
              table={{ columns: ['Status', 'Documents'], rows: a.success_vs_failure.map((x) => [x.name, x.value]) }}
              footer={
                <ul className="flex flex-wrap gap-x-5 gap-y-2 text-xs">
                  <li className="flex items-center gap-1.5"><CheckCircle2 className="size-3.5 text-success" /> Completed <b className="t-num">{t.completed}</b></li>
                  <li className="flex items-center gap-1.5"><CircleAlert className="size-3.5 text-destructive" /> Failed <b className="t-num">{t.failed}</b></li>
                  <li className="flex items-center gap-1.5"><Clock3 className="size-3.5 text-muted-foreground" /> In progress <b className="t-num">{t.processing}</b></li>
                </ul>
              }>
              <Donut data={a.success_vs_failure} colors={['var(--status-good)', 'var(--status-critical)', 'var(--chart-1)']} centre={{ value: t.total, label: 'documents' }} />
            </ChartCard>
            <ChartCard title="Assistant answers" description="Answered with evidence versus declined"
              table={{ columns: ['Outcome', 'Questions'], rows: [['Answered', answered], ['Declined', abstained]] }}
              footer={<Legend items={[{ label: 'Answered', color: 'var(--chart-1)', value: answered }, { label: 'Declined (not in document)', color: 'var(--chart-2)', value: abstained }]} />}>
              {answered + abstained === 0 ? <p className="t-meta py-16 text-center">No questions asked yet.</p> : <Donut data={[{ name: 'Answered', value: answered }, { name: 'Declined', value: abstained }]} colors={['var(--chart-1)', 'var(--chart-2)']} centre={{ value: answered + abstained, label: 'questions' }} />}
            </ChartCard>
            <ChartCard title="Text source" description="Pages read from the PDF text layer versus OCR"
              table={{ columns: ['Source', 'Pages'], rows: a.page_sources.map((x) => [x.name, x.value]) }}
              footer={<Legend items={a.page_sources.map((x, i) => ({ label: x.name, color: i === 0 ? 'var(--chart-1)' : 'var(--chart-2)', value: x.value }))} />}>
              <Donut data={a.page_sources} colors={['var(--chart-1)', 'var(--chart-2)']} centre={{ value: a.page_sources.reduce((s, x) => s + x.value, 0), label: 'pages' }} />
            </ChartCard>
            <ChartCard title="Field confidence" description="Extraction heuristic, all extracted fields" table={{ columns: ['Level', 'Fields'], rows: a.field_confidence.map((x) => [x.level, x.count]) }}>
              <Columns data={a.field_confidence.map((x) => ({ level: x.level[0].toUpperCase() + x.level.slice(1), count: x.count }))} xKey="level" yKey="count" name="Fields" />
            </ChartCard>
          </Stagger>

          <ChartCard title="Recent processing time" description="Seconds per document, most recent uploads" table={{ columns: ['Document', 'Seconds'], rows: a.processing_performance.map((x) => [x.name, x.seconds]) }}>
            {a.processing_performance.length === 0 ? <p className="t-meta py-10 text-center">No completed documents yet.</p> : <HBars data={a.processing_performance.map((x) => ({ name: x.name, value: x.seconds }))} nameKey="name" valueKey="value" unit=" s" color="var(--chart-1)" />}
          </ChartCard>
        </div>
      )}
    </div>
  )
}
