import { formatCell, isNumeric } from './chart'
import type { Result, Table } from './db'

const SUMS = 'sum|avg|mean|median|min|max|round|abs|any_value|first|last'
const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/** Columns that were read as amounts of money when the file opened, with their symbol. */
export function moneyColumns(tables: Pick<Table, 'name' | 'fixes'>[]): Map<string, string> {
  const found = new Map<string, string>()
  for (const f of tables.flatMap((t) => t.fixes)) {
    const symbol = f.kind === 'number' && f.chosen !== null && /amounts in (\S+?)[,.]?(\s|$)/.exec(f.text)?.[1]
    if (symbol && f.column) found.set(f.column.toLowerCase(), symbol)
  }
  return found
}

/** The currency symbol for each result column, or null. Counts and percentages of money aren't money. */
export function currencies(sql: string, result: Result, money: Map<string, string>): (string | null)[] {
  return result.columns.map((c) => {
    if (!isNumeric(c.type)) return null
    for (const [name, symbol] of money) {
      const column = `(?:\\w+\\.)?"?${escape(name)}"?`
      const value = `(?:(?:${SUMS})\\s*\\(\\s*)*${column}(?:\\s*\\)|\\s*,\\s*\\d+)*`
      if (new RegExp(`^${value}$`, 'i').test(c.name)) return symbol
      // "SUM(amount) AS total": the whole expression has to be the money column.
      if (new RegExp(`(?:select|,)\\s*(?:distinct\\s+)?${value}\\s+(?:as\\s+)?"?${escape(c.name)}"?\\s*(?:,|from\\b|$)`, 'i').test(sql)) return symbol
    }
    return null
  })
}

/** A tidy-up the visitor switched off, rather than a question still waiting for them. Questions start "Mostly", "Is", or are about repeated rows. */
export const isUndone = (f: Pick<Table, 'fixes'>['fixes'][number]) => f.chosen === null && f.kind !== 'duplicate' && !/^(Mostly|Is) /.test(f.text)

export type Format = (v: string | null) => string

/** One format per column, so every value in it has the same number of decimals. */
export function formatters(result: Result, symbols: (string | null)[] = []): Format[] {
  return result.columns.map((c, i) => {
    const plain: Format = (v) => formatCell(v, c.type, c.name)
    if (!isNumeric(c.type)) return plain
    const values = result.rows.flatMap((r) => (r[i] === null ? [] : [Number(r[i])]))
    if (values.some((n) => !Number.isFinite(n) || (Number.isInteger(n) && !Number.isSafeInteger(n)))) return plain
    const symbol = symbols[i] ?? ''
    // Years and ids are shown as they are.
    if (!symbol && values.some((n) => Number.isInteger(n) && plain(String(n)) !== n.toLocaleString())) return plain
    const small = values.some((n) => n !== 0 && Math.abs(n) < 0.1)
    const places = (n: number) => { for (let d = 0; d < 4; d++) if (Math.abs(n - Number(n.toFixed(d))) < 1e-9) return d; return 4 }
    const needed = Math.min(small && !symbol ? 4 : 2, Math.max(0, ...values.map(places)))
    const digits = symbol && needed ? 2 : needed
    return (v) => {
      if (v === null) return '–'
      const n = Number(v)
      return `${n < 0 ? '-' : ''}${symbol}${Math.abs(n).toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits })}`
    }
  })
}

export type Sort = 'high' | 'low' | 'query'

/** Does the query itself choose the order? An ORDER BY inside brackets only orders that part. */
export function setsOrder(sql: string): boolean {
  let code = sql.replace(/'(?:[^']|'')*'/g, "''").replace(/--.*$/gm, '')
  for (let before = ''; before !== code;) { before = code; code = code.replace(/\([^()]*\)/g, ' ') }
  return /\border\s+by\b/i.test(code)
}

export function sortRows(rows: Result['rows'], value: number, sort: Sort): Result['rows'] {
  if (sort === 'query') return rows
  const by = sort === 'high' ? -1 : 1
  return [...rows].sort((a, b) => (a[value] === null ? 1 : b[value] === null ? -1 : by * (Number(a[value]) - Number(b[value]))))
}
