import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { chartRows, columnTitle, type ChartSpec } from '../lib/chart'
import type { Result } from '../lib/db'
import type { Format } from '../lib/format'
import BarRows from './BarRows'

const compact = new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 })
const tick = { fill: 'var(--soft)', fontSize: 13 }
const box = { background: 'var(--field)', border: '1px solid var(--line)', borderRadius: 6, color: 'var(--ink)' }

/** `rows` are the result's rows in the order chosen on the page. Lines always run through time. */
export default function ResultChart({ result, rows, spec, formats, symbol }: { result: Result; rows: Result['rows']; spec: ChartSpec; formats: Format[]; symbol: string | null }) {
  const { label, value, type } = spec
  const name = columnTitle(result.columns[value].name)
  const data = type === 'line' ? chartRows(result, spec).map((r) => ({ label: formats[label](r[label]), value: r[value] === null ? null : Number(r[value]) })) : []
  return (
    <figure aria-label={`${name} by ${columnTitle(result.columns[label].name)}`}>
      <figcaption className="mb-2 text-sm text-soft">{name}</figcaption>
      {type === 'bar' ? <BarRows rows={rows} label={label} value={value} labels={formats[label]} values={formats[value]} /> : (
        <ResponsiveContainer width="100%" height={320}>
          <LineChart data={data} margin={{ top: 8, right: 16, bottom: 4, left: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--line)" />
            <XAxis dataKey="label" tick={tick} tickLine={false} axisLine={{ stroke: 'var(--line)' }} minTickGap={24} />
            <YAxis tick={tick} tickLine={false} axisLine={false} tickFormatter={(v) => `${v < 0 ? '-' : ''}${symbol ?? ''}${compact.format(Math.abs(v))}`} width={60} />
            <Tooltip cursor={{ stroke: 'var(--soft)' }} contentStyle={box} itemStyle={{ color: 'var(--ink)' }} formatter={(v) => [formats[value](String(v)), name]} />
            <Line dataKey="value" stroke="var(--mark)" strokeWidth={2.5} dot={data.length <= 31 ? { r: 4, fill: 'var(--mark)', stroke: 'var(--card)', strokeWidth: 2 } : false} activeDot={{ r: 6 }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      )}
    </figure>
  )
}
