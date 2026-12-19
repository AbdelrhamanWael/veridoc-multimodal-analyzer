import { type ReactNode } from 'react'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { cn } from '@/lib/utils'

/** Shared chart anatomy: recessive grid and axes, text in text tokens, tooltip as an HTML card. */
export const AXIS = { fontSize: 11, fill: 'var(--viz-text-2)' }
export const GRID = { stroke: 'var(--border)', strokeDasharray: '3 4', vertical: false as const }

export function ChartCard({ title, description, children, className, table, footer }: {
  title: string
  description?: string
  children: ReactNode
  className?: string
  table?: { columns: string[]; rows: (string | number)[][] }
  footer?: ReactNode
}) {
  return (
    <section className={cn('surface flex flex-col p-5', className)}>
      <header className="mb-4">
        <h3 className="t-h2">{title}</h3>
        {description && <p className="t-meta mt-0.5">{description}</p>}
      </header>
      <div className="min-h-0 flex-1">{children}</div>
      {footer && <div className="mt-3">{footer}</div>}
      {table && (
        <table className="sr-only">
          <caption>{title}</caption>
          <thead><tr>{table.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
          <tbody>{table.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
        </table>
      )}
    </section>
  )
}

export function ChartTooltip({ active, payload, label, unit, format }: {
  active?: boolean
  payload?: { name?: string; value?: number | string; color?: string; payload?: Record<string, unknown> }[]
  label?: string | number
  unit?: string
  format?: (v: number | string) => string
}) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-lg border bg-popover px-3 py-2 text-xs shadow-[var(--shadow-pop)]">
      {label !== undefined && label !== '' && <p className="mb-1 font-medium text-popover-foreground">{label}</p>}
      {payload.map((p, i) => (
        <p key={i} className="flex items-center gap-2 text-muted-foreground">
          <span className="size-2 rounded-sm" style={{ background: p.color }} />
          <span>{p.name}</span>
          <span className="t-num ml-auto pl-3 font-medium text-popover-foreground">{format ? format(p.value as number) : p.value}{unit ?? ''}</span>
        </p>
      ))}
    </div>
  )
}

export function Legend({ items }: { items: { label: string; color: string; value?: string | number }[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1.5">
      {items.map((i) => (
        <li key={i.label} className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <span className="size-2.5 rounded-[3px]" style={{ background: i.color }} />
          {i.label}
          {i.value !== undefined && <span className="t-num font-medium text-foreground">{i.value}</span>}
        </li>
      ))}
    </ul>
  )
}

export function TimeSeries({ data, height = 220, name = 'Uploads' }: { data: { date: string; uploads: number }[]; height?: number; name?: string }) {
  const fmt = (d: string) => new Date(d + 'T00:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
  return (
    <div style={{ height }} role="img" aria-label={`${name} per day`}>
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: -18 }}>
          <defs>
            <linearGradient id="ts-fill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="var(--chart-1)" stopOpacity={0.28} />
              <stop offset="1" stopColor="var(--chart-1)" stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid {...GRID} />
          <XAxis dataKey="date" tickFormatter={fmt} tick={AXIS} tickLine={false} axisLine={false} minTickGap={24} />
          <YAxis allowDecimals={false} tick={AXIS} tickLine={false} axisLine={false} width={40} />
          <Tooltip content={<ChartTooltip />} labelFormatter={(l) => fmt(String(l))} cursor={{ stroke: 'var(--border)' }} />
          <Area type="monotone" dataKey="uploads" name={name} stroke="var(--chart-1)" strokeWidth={2} fill="url(#ts-fill)" dot={false} activeDot={{ r: 4.5, strokeWidth: 2, stroke: 'var(--card)' }} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  )
}

/** Horizontal single-series bars with the value written at the end of each bar. */
export function HBars({ data, nameKey, valueKey, color = 'var(--chart-1)', height, unit = '', format }: {
  data: Record<string, string | number>[]
  nameKey: string
  valueKey: string
  color?: string
  height?: number
  unit?: string
  format?: (v: number) => string
}) {
  const h = height ?? Math.max(120, data.length * 34 + 16)
  return (
    <div style={{ height: h }} role="img" aria-label="Bar chart">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 0, right: 44, bottom: 0, left: 0 }} barCategoryGap={10}>
          <XAxis type="number" hide />
          <YAxis type="category" dataKey={nameKey} width={128} tick={{ ...AXIS, fill: 'var(--viz-text)' }} tickLine={false} axisLine={false} />
          <Tooltip cursor={{ fill: 'var(--muted)', opacity: 0.6 }} content={<ChartTooltip unit={unit} format={format as never} />} />
          <Bar dataKey={valueKey} fill={color} radius={[0, 4, 4, 0]} barSize={14} label={{ position: 'right', fill: 'var(--viz-text)', fontSize: 11, formatter: (v: unknown) => (format ? format(Number(v)) : String(v)) + unit }} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

export function Columns({ data, xKey, yKey, color = 'var(--chart-1)', height = 200, name = 'Documents' }: {
  data: Record<string, string | number>[]
  xKey: string
  yKey: string
  color?: string
  height?: number
  name?: string
}) {
  return (
    <div style={{ height }} role="img" aria-label="Column chart">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: -18 }} barCategoryGap="22%">
          <CartesianGrid {...GRID} />
          <XAxis dataKey={xKey} tick={AXIS} tickLine={false} axisLine={false} interval={0} />
          <YAxis allowDecimals={false} tick={AXIS} tickLine={false} axisLine={false} width={40} />
          <Tooltip cursor={{ fill: 'var(--muted)', opacity: 0.6 }} content={<ChartTooltip />} />
          <Bar dataKey={yKey} name={name} fill={color} radius={[4, 4, 0, 0]} maxBarSize={36} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

/** Donut with a centre total. Segments are separated by a surface-coloured gap; the legend carries the values. */
export function Donut({ data, colors, height = 180, centre }: { data: { name: string; value: number }[]; colors: string[]; height?: number; centre?: { value: string | number; label: string } }) {
  const total = data.reduce((a, d) => a + d.value, 0)
  return (
    <div className="relative" style={{ height }} role="img" aria-label="Donut chart">
      <ResponsiveContainer width="100%" height="100%">
        <PieChart>
          <Tooltip content={<ChartTooltip />} />
          <Pie data={total ? data : [{ name: 'None', value: 1 }]} dataKey="value" nameKey="name" innerRadius="64%" outerRadius="92%" paddingAngle={total ? 2 : 0} stroke="var(--card)" strokeWidth={2} cornerRadius={4}>
            {(total ? data : [{ name: 'None', value: 1 }]).map((d, i) => <Cell key={d.name} fill={total ? colors[i % colors.length] : 'var(--muted)'} />)}
          </Pie>
        </PieChart>
      </ResponsiveContainer>
      {centre && (
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-2xl font-semibold t-num">{centre.value}</span>
          <span className="t-meta">{centre.label}</span>
        </div>
      )}
    </div>
  )
}
