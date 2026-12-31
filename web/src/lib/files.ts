export type Cell = string | number | boolean | Date | null | undefined

/** File or sheet name -> a safe, unused table name. */
export function tableName(name: string, used: Iterable<string>): string {
  const taken = new Set([...used].map((u) => u.toLowerCase()))
  let base = name
    .replace(/\.[^.]+$/, '')
    .toLowerCase()
    .replace(/[^\p{L}\p{M}\p{N}]+/gu, '_')
    .replace(/^_+|_+$/g, '')
  if (!base) base = 'data'
  if (/^\d/.test(base)) base = `t_${base}`
  let out = base
  for (let i = 2; taken.has(out); i++) out = `${base}_${i}`
  return out
}

/** "Monthly Salary" -> monthly_salary. Small models often forget to quote names with spaces. */
export function columnNames(names: string[], reserved: ReadonlySet<string>): string[] {
  const out: string[] = []
  names.forEach((name, i) => {
    let base = name
      .replace(/([\p{Ll}\p{N}])(\p{Lu})/gu, '$1_$2')
      .toLowerCase()
      .replace(/%/g, ' percent ')
      .replace(/[^\p{L}\p{M}\p{N}]+/gu, '_')
      .replace(/^_+|_+$/g, '')
    if (!base) base = `column_${i + 1}`
    if (/^\d/.test(base)) base = `c_${base}`
    if (reserved.has(base)) base += '_value'
    let unique = base
    for (let n = 2; out.includes(unique); n++) unique = `${base}_${n}`
    out.push(unique)
  })
  return out
}

const pad = (n: number) => String(n).padStart(2, '0')

function cellText(v: Cell): string {
  if (v === null || v === undefined) return ''
  if (v instanceof Date) {
    // Excel dates have no time zone; the reader returns them as UTC.
    const d = `${v.getUTCFullYear()}-${pad(v.getUTCMonth() + 1)}-${pad(v.getUTCDate())}`
    const t = `${pad(v.getUTCHours())}:${pad(v.getUTCMinutes())}:${pad(v.getUTCSeconds())}`
    return t === '00:00:00' ? d : `${d} ${t}`
  }
  return String(v)
}

/** Rows -> CSV, so Excel sheets and CSV files share one import path. */
export function toCsv(rows: Cell[][]): string {
  return rows
    .map((r) => r.map((c) => { const s = cellText(c); return /[",\r\n]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s }).join(','))
    .join('\n')
}

/** Drop blank rows and columns around the data, and name any unnamed columns. */
export function trimSheet(rows: Cell[][]): Cell[][] {
  const blank = (c: Cell) => c === null || c === undefined || c === ''
  const kept = rows.filter((r) => r.some((c) => !blank(c)))
  if (!kept.length) return []
  const width = Math.max(...kept.map((r) => r.length))
  const cols = [...Array(width).keys()].filter((i) => kept.some((r) => !blank(r[i])))
  return nameBlanks(kept.map((r) => cols.map((i) => r[i])))
}

const isBlank = (c: Cell) => c === null || c === undefined || c === ''
const nameBlanks = (rows: Cell[][]) => [rows[0].map((c, i) => (isBlank(c) ? `column_${i + 1}` : c)), ...rows.slice(1)]

/** Skip title lines above the headings, such as a lone "Sales report 2025". Expects trimSheet's output. */
export function findHeader(rows: Cell[][]): { data: Cell[][]; skipped: string[] } {
  if (!rows.length || rows[0].length < 3) return { data: rows, skipped: [] }
  const filled = (r: Cell[], i: number) => r.filter((c) => !isBlank(c) && !(i === 0 && /^column_\d+$/.test(String(c)))).length
  let start = 0
  while (start < Math.min(5, rows.length - 2) && filled(rows[start], start) === 1) start++
  if (!start || filled(rows[start], start) < 3) return { data: rows, skipped: [] }
  return { data: nameBlanks(rows.slice(start)), skipped: rows.slice(0, start).map((r) => String(r.find((c, i) => !isBlank(c) && c !== `column_${i + 1}`) ?? '')) }
}

/** Excel often saves CSV files in an older Windows encoding or UTF-16. DuckDB needs UTF-8. */
export function toUtf8(data: Uint8Array): Uint8Array {
  if (data[0] === 0xff && data[1] === 0xfe) return new TextEncoder().encode(new TextDecoder('utf-16le').decode(data))
  try {
    new TextDecoder('utf-8', { fatal: true }).decode(data)
    return data
  } catch {
    return new TextEncoder().encode(new TextDecoder('windows-1252').decode(data))
  }
}
