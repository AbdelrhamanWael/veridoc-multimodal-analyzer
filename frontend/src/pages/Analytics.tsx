import { useState } from 'react'
import { CheckCircle2, CircleAlert, Clock3 } from 'lucide-react'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { Skeleton } from '@/components/ui/skeleton'
import { ErrorState, PageHeader, Stagger } from '@/components/app/common'
import { ChartCard, Columns, Donut, HBars, Legend, TimeSeries } from '@/components/app/charts'
import { useAnalytics } from '@/hooks/queries'
import { ABSTAIN_LABEL, formatBytes, formatDuration, typeMeta } from '@/lib/format'
import type { EvalSummary } from '@/types/api'

const STAGE_NAMES: Record<string, string> = { preprocessing: 'Preprocessing', ocr: 'Text recognition', classification: 'Classification', extraction: 'Extraction', indexing: 'Indexing', queued: 'Queued', done: 'Finished' }
const STATE_NAMES: Record<string, string> = { extracted: 'Extracted', low_quality: 'Low quality', ambiguous: 'Ambiguous', missing: 'Not found', corrected: 'Corrected by user' }

function Tile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="surface p-4">
      <p className="t-label text-muted-foreground">{label}</p>
      <p className="mt-2 text-2xl font-semibold t-num">{value}</p>
      {sub && <p className="t-meta mt-1">{sub}</p>}
    </div>
  )
}

const pct = (v: number | null | undefined) => (v === null || v === undefined ? '-' : `${(v * 100).toFixed(1)}%`)

function EvalBlock({ title, e }: { title: string; e: EvalSummary }) {
  const qa = e.qa as Record<string, number | null> | null | undefined
  return (
    <div className="rounded-lg border p-3 text-xs">
      <p className="font-medium text-foreground">{title}</p>
      <p className="t-meta mt-0.5">{e.kind}{e.generated ? `, run ${e.generated.slice(0, 10)}` : ''}</p>
      {qa && (
        <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1">
          {Object.entries(qa).map(([k, v]) => (
            <div key={k} className="flex justify-between gap-2"><dt className="text-muted-foreground">{k.replace(/_/g, ' ')}</dt><dd className="t-num font-medium">{typeof v === 'number' && v <= 1 && !k.includes('question') ? pct(v) : String(v ?? '-')}</dd></div>
          ))}
        </dl>
      )}
    </div>
  )
}

export default function AnalyticsPage() {
  const [days, setDays] = useState('14')
  const q = useAnalytics(Number(days))
  if (q.isError) return <ErrorState message={q.error.message} onRetry={() => void q.refetch()} />
  const a = q.data
  const t = a?.totals
  const as = a?.assistant
  const noData = t && t.total === 0 && (as?.questions ?? 0) === 0

  return (
    <div>
      <PageHeader title="Analytics"
        description={a ? `Showing ${a.range.start} to ${a.range.end}. Documents are counted by upload date and questions by the day they were asked; every chart below follows this range.` : 'Computed from the documents and questions stored in this workspace.'}
        actions={<ToggleGroup type="single" value={days} onValueChange={(v) => v && setDays(v)} variant="outline" aria-label="Time range"><ToggleGroupItem value="7">7 days</ToggleGroupItem><ToggleGroupItem value="14">14 days</ToggleGroupItem><ToggleGroupItem value="30">30 days</ToggleGroupItem></ToggleGroup>} />
      {q.isLoading && <div className="grid gap-4 md:grid-cols-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-72" />)}</div>}
      {noData && <p className="surface p-10 text-center text-sm text-muted-foreground">No documents were uploaded in the last {days} days. {a && a.lifetime.total > 0 ? `This workspace holds ${a.lifetime.total} documents in total; choose a longer range to include them.` : 'Upload and process a document to populate these charts.'}</p>}
      {a && t && as && !noData && (
        <div className="space-y-4">
          <Stagger className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Tile label="Documents" value={String(t.total)} sub={`${t.pages_total} pages, ${formatBytes(t.upload_bytes)} of original uploads`} />
            <Tile label="Completed runs" value={t.success_rate !== null ? `${t.success_rate}%` : '-'} sub={`${t.completed} completed, ${t.failed} failed of finished runs`} />
            <Tile label="Avg. processing" value={formatDuration(t.avg_processing_ms)} sub="completed runs only" />
            <Tile label="Questions asked" value={String(as.questions)} sub={`${as.answered} answered, ${as.abstained} declined, ${as.clarifications} clarifications`} />
          </Stagger>

          <Stagger delay={0.05} className="grid gap-4 lg:grid-cols-2">
            <ChartCard title="Uploads over time" description={`Documents added per day, last ${days} days`} table={{ columns: ['Date', 'Uploads'], rows: a.uploads_over_time.map((p) => [p.date, p.uploads]) }}>
              <TimeSeries data={a.uploads_over_time} />
            </ChartCard>
            <ChartCard title="Document type distribution" description="Automatic classification (heuristic, not verified)" table={{ columns: ['Type', 'Documents'], rows: a.type_distribution.map((x) => [x.type, x.count]) }}>
              <HBars data={a.type_distribution.map((x) => ({ name: typeMeta(x.type).label, value: x.count }))} nameKey="name" valueKey="value" />
            </ChartCard>
            <ChartCard title="Processing time" description="Completed runs only, by total time"
              table={{ columns: ['Range', 'Documents'], rows: a.processing_time_distribution.map((x) => [x.range, x.documents]) }}
              footer={a.processing_time_range_ms.min !== null ? <p className="t-meta">Fastest {formatDuration(a.processing_time_range_ms.min)}, slowest {formatDuration(a.processing_time_range_ms.max)}</p> : undefined}>
              {a.processing_time_distribution.every((x) => x.documents === 0) ? <p className="t-meta py-16 text-center">No completed runs in this range.</p> : <Columns data={a.processing_time_distribution} xKey="range" yKey="documents" />}
            </ChartCard>
            <ChartCard title="Average time per stage" description="Where processing time goes (completed runs)" table={{ columns: ['Stage', 'Milliseconds'], rows: a.stage_durations.map((s) => [s.stage, s.avg_ms]) }}>
              <HBars data={a.stage_durations.map((s) => ({ name: STAGE_NAMES[s.stage] ?? s.stage, value: Math.round(s.avg_ms / 100) / 10 }))} nameKey="name" valueKey="value" unit=" s" color="var(--chart-2)" />
            </ChartCard>
            <ChartCard title="Processing status" description="Outcome of every upload in the range"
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
            <ChartCard title="Failures by stage" description="The stage that was running when a run failed"
              table={{ columns: ['Stage', 'Failures'], rows: a.failures_by_stage.map((x) => [x.stage, x.count]) }}>
              {a.failures_by_stage.length === 0 ? <p className="t-meta py-16 text-center">No failed runs in this range.</p> : <HBars data={a.failures_by_stage.map((x) => ({ name: STAGE_NAMES[x.stage] ?? x.stage, value: x.count }))} nameKey="name" valueKey="value" color="var(--chart-2)" />}
            </ChartCard>
            <ChartCard title="OCR confidence" description="Mean recognition confidence per scanned document (a quality indicator, not accuracy)" table={{ columns: ['Range', 'Documents'], rows: a.ocr_confidence_distribution.map((x) => [x.range, x.documents]) }}>
              {a.ocr_confidence_distribution.every((x) => x.documents === 0) ? <p className="t-meta py-16 text-center">No scanned documents in this range. PDFs with a text layer skip OCR.</p> : <Columns data={a.ocr_confidence_distribution} xKey="range" yKey="documents" />}
            </ChartCard>
            <ChartCard title="Text source" description="Pages read from the PDF text layer versus OCR"
              table={{ columns: ['Source', 'Pages'], rows: a.page_sources.map((x) => [x.name, x.value]) }}
              footer={<Legend items={a.page_sources.map((x, i) => ({ label: x.name, color: i === 0 ? 'var(--chart-1)' : 'var(--chart-2)', value: x.value }))} />}>
              <Donut data={a.page_sources} colors={['var(--chart-1)', 'var(--chart-2)']} centre={{ value: a.page_sources.reduce((s, x) => s + x.value, 0), label: 'pages' }} />
            </ChartCard>
            <ChartCard title="Extraction state of fields" description="Core and table fields of completed documents"
              table={{ columns: ['State', 'Fields'], rows: a.field_states.map((x) => [STATE_NAMES[x.state] ?? x.state, x.count]) }}>
              {a.field_states.length === 0 ? <p className="t-meta py-16 text-center">No extracted fields in this range.</p> : <HBars data={a.field_states.map((x) => ({ name: STATE_NAMES[x.state] ?? x.state, value: x.count }))} nameKey="name" valueKey="value" />}
            </ChartCard>
            <ChartCard title="Field confidence" description="Heuristic strategy score, not accuracy; only fields that have a value" table={{ columns: ['Level', 'Fields'], rows: a.field_confidence.map((x) => [x.level, x.count]) }}>
              <Columns data={a.field_confidence.map((x) => ({ level: x.level[0].toUpperCase() + x.level.slice(1), count: x.count }))} xKey="level" yKey="count" name="Fields" />
            </ChartCard>
            <ChartCard title="Assistant behaviour" description="What the assistant did. Answered does not mean correct."
              table={{ columns: ['Outcome', 'Questions'], rows: [['Answered', as.answered], ['Declined', as.abstained], ['Asked to clarify', as.clarifications]] }}
              footer={<Legend items={[{ label: 'Answered', color: 'var(--chart-1)', value: as.answered }, { label: 'Declined', color: 'var(--chart-2)', value: as.abstained }, { label: 'Asked to clarify', color: 'var(--chart-3)', value: as.clarifications }]} />}>
              {as.questions === 0 ? <p className="t-meta py-16 text-center">No questions asked in this range.</p> : <Donut data={[{ name: 'Answered', value: as.answered }, { name: 'Declined', value: as.abstained }, { name: 'Asked to clarify', value: as.clarifications }]} colors={['var(--chart-1)', 'var(--chart-2)', 'var(--chart-3)']} centre={{ value: as.questions, label: 'questions' }} />}
            </ChartCard>
            <ChartCard title="Why the assistant declined" description="Reason recorded for each declined question"
              table={{ columns: ['Reason', 'Questions'], rows: as.by_abstain_code.map((x) => [ABSTAIN_LABEL[x.code] ?? x.code, x.count]) }}
              footer={as.uses_correction > 0 ? <p className="t-meta">{as.uses_correction} answers relied on a value you corrected.</p> : undefined}>
              {as.by_abstain_code.length === 0 ? <p className="t-meta py-16 text-center">No declined questions in this range.</p> : <HBars data={as.by_abstain_code.map((x) => ({ name: ABSTAIN_LABEL[x.code] ?? x.code, value: x.count }))} nameKey="name" valueKey="value" color="var(--chart-2)" />}
            </ChartCard>
          </Stagger>

          <ChartCard title="Extraction coverage by document type" description="Share of core and table fields that were found, with fields flagged for review (completed documents in range)"
            table={{ columns: ['Type', 'Documents', 'Fields', 'Found', 'Low quality', 'Ambiguous'], rows: a.extraction_by_type.map((x) => [x.type, x.documents, x.fields, x.found, x.low_quality, x.ambiguous]) }}>
            {a.extraction_by_type.length === 0 ? <p className="t-meta py-10 text-center">No completed documents in this range.</p> : (
              <div className="overflow-x-auto"><table className="w-full text-sm">
                <thead><tr className="text-left text-xs text-muted-foreground"><th className="py-1.5 pr-3 font-medium">Type</th><th className="px-3 font-medium">Documents</th><th className="px-3 font-medium">Fields found</th><th className="px-3 font-medium">Coverage</th><th className="px-3 font-medium">Low quality</th><th className="px-3 font-medium">Ambiguous</th></tr></thead>
                <tbody>{a.extraction_by_type.map((x) => (
                  <tr key={x.type} className="border-t"><td className="py-1.5 pr-3">{typeMeta(x.type).label}</td><td className="t-num px-3">{x.documents}</td><td className="t-num px-3">{x.found} / {x.fields}</td><td className="t-num px-3">{x.coverage !== null ? `${x.coverage}%` : '-'}</td><td className="t-num px-3">{x.low_quality}</td><td className="t-num px-3">{x.ambiguous}</td></tr>
                ))}</tbody>
              </table></div>
            )}
          </ChartCard>

          <ChartCard title="Recent processing time" description="Seconds per completed document, most recent uploads in range" table={{ columns: ['Document', 'Seconds'], rows: a.processing_performance.map((x) => [x.name, x.seconds]) }}>
            {a.processing_performance.length === 0 ? <p className="t-meta py-10 text-center">No completed documents in this range.</p> : <HBars data={a.processing_performance.map((x) => ({ name: x.name, value: x.seconds }))} nameKey="name" valueKey="value" unit=" s" color="var(--chart-1)" />}
          </ChartCard>

          <section className="surface space-y-3 p-5">
            <header>
              <h3 className="t-h2">Measured quality</h3>
              <p className="t-meta mt-0.5">Correctness can only be measured on labelled questions, so it is reported here and nowhere else. These numbers do not depend on the range above, and they come from synthetic documents, not from yours.</p>
            </header>
            {!a.evaluation.available ? <p className="t-meta">The evaluation has not been run in this installation.</p> : (
              <div className="grid gap-3 md:grid-cols-2">
                {a.evaluation.regression && <EvalBlock title="Regression set" e={a.evaluation.regression} />}
                {a.evaluation.independent && <EvalBlock title="Independent set" e={a.evaluation.independent} />}
              </div>
            )}
          </section>

          <p className="t-meta">Whole workspace, all time: {a.lifetime.total} documents, {a.lifetime.pages_total} pages, {formatBytes(a.lifetime.upload_bytes)} of original uploads.</p>
        </div>
      )}
    </div>
  )
}
