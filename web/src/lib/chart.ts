import type { Result } from './db'

export type ChartSpec = { type: 'line' | 'bar'; label: number; value: number }

const PERIOD = /(^|[^a-z])(year|month|day|week|quarter|date|hour)(?![a-z])/i // not "monthly_salary"

export const isNumeric = (t: string) => /^(U?(TINY|SMALL|BIG|HUGE)?INT(EGER)?|DOUBLE|FLOAT|REAL|DECIMAL)/i.test(t)
const isTime = (t: string) => /^(DATE|TIMESTAMP)/i.test(t)

/** Pick a chart, or null when a table is the better answer. */
export function pickChart(r: Result): ChartSpec | null {
  const n = r.rows.length
  if (n < 2 || r.columns.length < 2 || r.truncated) return null
  const time = r.columns.findIndex((c) => isTime(c.type) || PERIOD.test(c.name))
  const text = r.columns.findIndex((c) => !isNumeric(c.type) && !isTime(c.type))
  const label = time >= 0 ? time : text
  if (label < 0) return null
  const value = r.columns.findIndex((c, i) => i !== label && isNumeric(c.type) && !/(^|_)id$/i.test(c.name))
  if (value < 0) return null
  const labels = new Set(r.rows.map((x) => x[label]))
  if (labels.size !== n) return null // repeated labels would need a second grouping
  if (time >= 0 && n >= 6 && n <= 400) return { type: 'line', label, value }
  return n <= 25 ? { type: 'bar', label, value } : null
}

/** Labels with an order of their own: dates, months, weekdays, and bands such as "18-25". Sorting them by value would scramble it. */
export function hasOwnOrder(r: Result, label: number): boolean {
  const c = r.columns[label]
  const seen = r.rows.flatMap((x) => (x[label] === null ? [] : [x[label].trim()]))
  return isTime(c.type) || PERIOD.test(c.name) || seen.every((v) => /^\d/.test(v)) || seen.every((v) => /^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|mon|tue|wed|thu|fri|sat|sun)[a-z]*\b/i.test(v))
}

/** Rows in drawing order. Lines run through time, even if the query didn't sort its rows. */
export function chartRows(r: Result, { type, label }: ChartSpec): Result['rows'] {
  if (type !== 'line') return r.rows
  if (isNumeric(r.columns[label].type)) return [...r.rows].sort((a, b) => Number(a[label]) - Number(b[label]))
  // Text such as "2025-03" sorts correctly; month names don't, so they keep the query's order.
  if (!r.rows.every((x) => x[label] === null || /^\d{4}(-|$)/.test(x[label]))) return r.rows
  return [...r.rows].sort((a, b) => (a[label] ?? '').localeCompare(b[label] ?? ''))
}

export function formatNumber(v: number): string {
  return v.toLocaleString(undefined, { maximumFractionDigits: Math.abs(v) < 1 ? 4 : 2 })
}

/** Show a value as text. Whole numbers that look like years or ids keep their digits as they are. */
export function formatCell(v: string | null, type: string, name: string): string {
  if (v === null) return '–'
  if (type === 'BOOLEAN') return v === 'true' ? 'Yes' : 'No'
  if (!isNumeric(type)) return v.replace(/ 00:00:00$/, '')
  const n = Number(v)
  if (!Number.isFinite(n) || (Number.isInteger(n) && !Number.isSafeInteger(n))) return v
  if (Number.isInteger(n) && (PERIOD.test(name) || /(^|_)(id|code|no|phone|pin)$/i.test(name))) return v.replace(/\.0+$/, '')
  return formatNumber(n)
}

const SUMMARY: Record<string, string> = { sum: 'Total', avg: 'Average', mean: 'Average', median: 'Median', min: 'Minimum', max: 'Maximum', count: 'Count of' }

/** A readable heading: "count_star()" becomes "Count" and "avg(unit_price)" becomes "Average unit price". */
export function columnTitle(name: string): string {
  const upper = (t: string) => t.charAt(0).toUpperCase() + t.slice(1)
  if (/^count(_star\(\)|\(\*\))$/i.test(name)) return 'Count'
  const call = /^(\w+)\((distinct )?"?([\p{L}\p{N}_ ]+)"?\)$/iu.exec(name)
  const word = call && SUMMARY[call[1].toLowerCase()]
  if (word) {
    const inner = call[3].replaceAll('_', ' ')
    if (call[2] && word === 'Count of') return `Distinct ${inner} count`
    return inner.toLowerCase().startsWith(word.toLowerCase()) ? upper(inner) : `${word} ${inner}`
  }
  return /[()]/.test(name) ? name : upper(name.replaceAll('_', ' '))
}
