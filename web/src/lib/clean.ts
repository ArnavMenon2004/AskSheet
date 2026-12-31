// Tidies messy spreadsheet values so the AI can use them. The database keeps the original table, and
// the table people ask about is rebuilt from it with the chosen changes, so any change can be undone.

type Query = (sql: string) => Promise<Record<string, unknown>[]>

/** `sql` turns a value (an SQL expression for the trimmed text) into the new value. */
export type Option = { label: string; sql: (x: string) => string }
export type Fix = {
  id: string
  kind: 'number' | 'date' | 'text' | 'total' | 'duplicate' | 'title' | 'heading'
  column?: string
  /** What was found, in plain words. */
  text: string
  options: Option[]
  /** The option in use, or null when the change is off. */
  chosen: number | null
}
export type Plan = { columns: string[]; fixes: Fix[]; types: Map<string, string> }

const quoted = (s: string) => `"${s.replaceAll('"', '""')}"`
const text = (s: string) => `'${s.replaceAll("'", "''")}'`
const list = (a: string[]) => a.map(text).join(', ')
const plural = (n: number, word: string) => `${n.toLocaleString('en-US')} ${word}${n === 1 ? '' : 's'}`

/** Mean "no value" in a column of numbers or dates. */
const MISSING = ['', 'n/a', 'na', 'n.a.', 'null', 'none', 'nil', 'nan', '-', '--', '–', '—', '?', '.', '#n/a', '#value!', '#ref!', '#div/0!', 'unknown', 'tbd', 'tba', 'not available']
/** Safe to blank out in a text column too. "None" and "NA" can be real answers there. */
const MISSING_TEXT = ['', 'n/a', '#n/a', '#value!', '#ref!', '#div/0!', '-', '--', '–', '—']

const CURRENCY = '₹|rs\\.?|inr|us\\$|usd|\\$|€|eur|£|gbp|¥'
const NUMBER = `^\\(?[+−-]?\\s*(${CURRENCY})?\\s*[+−-]?([0-9]+|[0-9]{1,3}(,[0-9]{2,3})*,[0-9]{3})?(\\.[0-9]+)?\\s*(%|${CURRENCY})?\\)?$`
const SYMBOL = `CASE WHEN regexp_matches(x, '₹|rs|inr', 'i') THEN '₹' WHEN regexp_matches(x, '\\$|usd', 'i') THEN '$' WHEN regexp_matches(x, '€|eur', 'i') THEN '€' WHEN regexp_matches(x, '£|gbp', 'i') THEN '£' WHEN contains(x, '¥') THEN '¥' END`

const TRIM = (c: string) => `trim(regexp_replace(${c}, '[\\s\\x{00A0}]+', ' ', 'g'))`
const isNumber = (x: string) => `(regexp_matches(${x}, '${NUMBER}', 'i') AND regexp_matches(${x}, '[0-9]'))`
const toNumber = (x: string) => `(CASE WHEN regexp_matches(${x}, '^\\(|[−-]') THEN -1 ELSE 1 END * TRY_CAST(regexp_replace(regexp_replace(${x}, '${CURRENCY}', '', 'gi'), '[^0-9.]', '', 'g') AS DOUBLE))`
const IS_NUMBER = isNumber('x')
const TO_NUMBER = toNumber('x')

// Dates: every separator becomes a space, and "3rd" becomes "3", so a few patterns cover most styles.
const day = (x: string) => `regexp_replace(regexp_replace(regexp_replace(${x}, '^(mon|tue|wed|thu|fri|sat|sun)[a-z]*[, ]+', '', 'i'), '([0-9])(st|nd|rd|th)\\b', '\\1', 'i'), '[\\s,/.-]+', ' ', 'g')`
const DATES: { shape: string; format: string; label: string }[] = [
  { shape: '[0-9]{1,2} [0-9]{1,2} [0-9]{4}', format: '%d %m %Y', label: 'day first' },
  { shape: '[0-9]{1,2} [0-9]{1,2} [0-9]{4}', format: '%m %d %Y', label: 'month first' },
  { shape: '[0-9]{1,2} [0-9]{1,2} [0-9]{2}', format: '%d %m %y', label: 'day first' },
  { shape: '[0-9]{1,2} [0-9]{1,2} [0-9]{2}', format: '%m %d %y', label: 'month first' },
  { shape: '[0-9]{4} [0-9]{1,2} [0-9]{1,2}', format: '%Y %m %d', label: 'year first' },
  ...['%b', '%B'].flatMap((m) => [
    { shape: '[0-9]{1,2} [a-z]{3,9} [0-9]{4}', format: `%d ${m} %Y`, label: 'day first' },
    { shape: '[0-9]{1,2} [a-z]{3,9} [0-9]{2}', format: `%d ${m} %y`, label: 'day first' },
    { shape: '[a-z]{3,9} [0-9]{1,2} [0-9]{4}', format: `${m} %d %Y`, label: 'month first' },
  ]),
]
const TIMES = [
  { shape: '', format: '' }, { shape: ' [0-9]{1,2}:[0-9]{2}', format: ' %H:%M' }, { shape: ' [0-9]{1,2}:[0-9]{2}:[0-9]{2}', format: ' %H:%M:%S' },
  { shape: ' [0-9]{1,2}:[0-9]{2} ?[ap]m', format: ' %I:%M %p' }, { shape: ' [0-9]{1,2}:[0-9]{2}:[0-9]{2} ?[ap]m', format: ' %I:%M:%S %p' },
]
/** 6/17/47 in old records means 1947, not 2047. Allow ten years ahead for plans and expiry dates. */
const century = (format: string, d: string) => (format.includes('%y') ? `(CASE WHEN ${d} > DATE '${new Date().getFullYear() + 10}-12-31' THEN ${d} - INTERVAL 100 YEAR ELSE ${d} END)` : d)

const PATTERNS = DATES.flatMap((d) => TIMES.map((t) => ({
  label: d.label,
  // `v` is the value after day() has tidied its separators.
  sql: (v: string) => `CASE WHEN regexp_matches(${v}, '^${d.shape}${t.shape}$', 'i') THEN ${century(d.format, `try_strptime(${t.format.includes('%p') ? `regexp_replace(${v}, '([0-9])([ap]m)$', '\\1 \\2', 'i')` : v}, '${d.format}${t.format}')`)} END`,
})))

type Value = { v: string; n: number }

export async function analyse(all: Query, table: string): Promise<Plan> {
  const info = (await all(`DESCRIBE ${table}`)).map((r) => ({ name: String(r.column_name), type: String(r.column_type) }))
  const plan: Plan = { columns: info.map((c) => c.name), fixes: [], types: new Map() }
  const texts = info.filter((c) => c.type === 'VARCHAR').map((c) => c.name)
  const [{ n }] = await all(`SELECT count(*)::INTEGER AS n FROM ${table}`)
  const rows = Number(n)
  if (!rows) return plan

  // A total under the data would be counted twice in every sum. Only the last three rows are checked.
  let where = ''
  if (texts.length && rows > 3) {
    const isTotal = texts.map((c) => `regexp_matches(coalesce(${quoted(c)}, ''), '^\\s*(grand |sub ?-?)?totals?\\s*:?\\s*$', 'i')`).join(' OR ')
    const found = await all(`SELECT rowid::INTEGER AS r FROM ${table} WHERE rowid >= ${rows - 3} AND (${isTotal})`)
    const [{ m }] = await all(`SELECT count(*)::INTEGER AS m FROM ${table} WHERE ${isTotal}`)
    if (found.length && found.length === Number(m)) {
      where = `rowid NOT IN (${found.map((r) => Number(r.r)).join(', ')})`
      plan.fixes.push({ id: 'total', kind: 'total', text: `Left out ${plural(found.length, 'total row')} at the bottom, so sums aren't doubled.`, options: [{ label: 'Leave out', sql: () => where }], chosen: 0 })
    }
  }

  for (const column of texts) {
    const fix = (await numberFix(all, table, column, where)) ?? (await dateFix(all, table, column, where)) ?? (await textFix(all, table, column, where))
    if (fix) plan.fixes.push(fix)
  }

  const [{ k }] = await all(`SELECT (SELECT count(*) FROM ${table})::INTEGER - (SELECT count(*) FROM (SELECT DISTINCT * FROM ${table}))::INTEGER AS k`)
  if (Number(k) && info.length > 1) {
    plan.fixes.push({ id: 'duplicate', kind: 'duplicate', text: `${plural(Number(k), 'row')} repeat${Number(k) === 1 ? 's' : ''} another row exactly. ${Number(k) === 1 ? 'It was' : 'They were'} kept, in case that's right.`, options: [{ label: 'Remove repeats', sql: () => '' }], chosen: null })
  }
  return plan
}

const values = (table: string, column: string, where: string) => `(SELECT ${TRIM(quoted(column))} AS x, count(*) AS n FROM ${table} WHERE ${quoted(column)} IS NOT NULL${where && ` AND ${where}`} GROUP BY 1)`
const MISS = `lower(x) IN (${list(MISSING)})`

async function numberFix(all: Query, table: string, column: string, where: string): Promise<Fix | null> {
  const [s] = await all(`SELECT coalesce(sum(n), 0)::INTEGER AS total, coalesce(sum(n) FILTER (${MISS}), 0)::INTEGER AS missing,
    coalesce(sum(n) FILTER (NOT ${MISS} AND ${IS_NUMBER}), 0)::INTEGER AS numbers, count(*) FILTER (NOT ${MISS} AND ${IS_NUMBER} AND x LIKE '%\\%%' ESCAPE '\\')::INTEGER AS percents,
    count(*) FILTER (NOT ${MISS} AND ${IS_NUMBER})::INTEGER AS kinds, coalesce(bool_or(regexp_matches(x, '^[+-]?0[0-9]')), false) AS code,
    count(DISTINCT CASE WHEN ${IS_NUMBER} THEN ${SYMBOL} END)::INTEGER AS symbols, max(CASE WHEN ${IS_NUMBER} THEN ${SYMBOL} END) AS symbol,
    coalesce(bool_and(${TO_NUMBER} = floor(${TO_NUMBER}) AND abs(${TO_NUMBER}) < 9e15) FILTER (NOT ${MISS} AND ${IS_NUMBER}), true) AS whole
    FROM ${values(table, column, where)}`)
  const [total, missing, numbers] = [Number(s.total), Number(s.missing), Number(s.numbers)]
  const odd = total - missing - numbers
  // Codes such as 00123, mixed currencies, and 5 next to 5% are left alone.
  if (!numbers || s.code || Number(s.symbols) > 1 || (Number(s.percents) && Number(s.percents) !== Number(s.kinds))) return null
  if (odd / (numbers + odd) > 0.1) return null
  const sql = (x: string) => `CASE WHEN ${isNumber(x)} THEN ${s.whole ? `CAST(${toNumber(x)} AS BIGINT)` : toNumber(x)} END`
  const shown = await examples(all, table, column, where, sql, IS_NUMBER)
  const strange = odd ? (await all(`SELECT x FROM ${values(table, column, where)} WHERE NOT ${MISS} AND NOT ${IS_NUMBER} ORDER BY n DESC, x LIMIT 3`)).map((r) => `“${String(r.x).slice(0, 25)}”`).join(', ') : ''
  const kind = Number(s.percents) ? 'percentages, without the % sign' : s.symbol ? `amounts in ${s.symbol}` : 'numbers'
  return {
    id: `c:${column}`, kind: 'number', column, options: [{ label: 'Read as numbers', sql }], chosen: odd ? null : 0,
    text: odd ? `Mostly ${kind}, but ${plural(odd, 'value')} can't be read that way (${strange}) and would become blank.`
      : `Read as ${kind}${shown}.${missing ? ` ${plural(missing, 'value')} such as “N/A” or “-” became blank.` : ''}`,
  }
}

const ORDERS = ['day first', 'month first', 'year first']
/** One column can mix 2- and 4-digit years, or short and long month names, so try every pattern in the same order. */
const readDate = (label: string, v: string) => `coalesce(${PATTERNS.filter((p) => p.label === label).map((p) => p.sql(v)).join(', ')})`
const readAs = (label: string, time: boolean) => (x: string) => (time ? readDate(label, day(x)) : `CAST(${readDate(label, day(x))} AS DATE)`)

async function dateFix(all: Query, table: string, column: string, where: string): Promise<Fix | null> {
  const from = values(table, column, where)
  const [s] = await all(`SELECT coalesce(sum(n) FILTER (NOT ${MISS}), 0)::INTEGER AS total, coalesce(sum(n) FILTER (${MISS}), 0)::INTEGER AS missing,
    ${ORDERS.map((o, i) => `coalesce(sum(n) FILTER (NOT ${MISS} AND year(d${i}) BETWEEN 1800 AND 2200), 0)::INTEGER AS p${i}, coalesce(bool_or(d${i} <> date_trunc('day', d${i})), false) AS t${i}`).join(', ')}
    FROM (SELECT x, n, ${ORDERS.map((o, i) => `${readDate(o, day('x'))} AS d${i}`).join(', ')} FROM ${from})`)
  const total = Number(s.total)
  const missing = Number(s.missing)
  const best = Math.max(...ORDERS.map((_, i) => Number(s[`p${i}`])))
  if (!best || best < total * 0.9) return null
  const options = ORDERS.flatMap((o, i) => (Number(s[`p${i}`]) === best ? [{ label: `Read as ${o}`, order: o, sql: readAs(o, Boolean(s[`t${i}`])) }] : []))
  // If both readings give the same dates (05/05/2025), it doesn't matter which is used.
  const differ = options.length > 1 ? (await all(`SELECT x FROM ${from} WHERE (${options[0].sql('x')}) IS DISTINCT FROM (${options[1].sql('x')}) ORDER BY n DESC, x LIMIT 1`))[0] : undefined
  if (!differ) options.length = 1
  const odd = total - best
  const strange = odd ? (await all(`SELECT x FROM ${from} WHERE NOT ${MISS} AND (${options[0].sql('x')}) IS NULL ORDER BY n DESC, x LIMIT 3`)).map((r) => `“${String(r.x).slice(0, 25)}”`).join(', ') : ''
  const sure = !differ && !odd
  const blank = missing ? ` ${plural(missing, 'value')} such as “N/A” or “-” ${sure ? 'became' : 'will become'} blank.` : ''
  const said = differ ? `Is ${differ.x} written day first or month first? Until you choose, it stays as text and date questions won't work.`
    : odd ? `Mostly dates, but ${plural(odd, 'value')} can't be read that way (${strange}) and would become blank.`
      : `Read as dates, ${options[0].order}${await examples(all, table, column, where, options[0].sql, 'true')}.`
  return { id: `c:${column}`, kind: 'date', column, options: options.map(({ label, sql }) => ({ label, sql })), chosen: sure ? 0 : null, text: said + blank }
}

async function textFix(all: Query, table: string, column: string, where: string): Promise<Fix | null> {
  const [s] = await all(`SELECT count(*)::INTEGER AS kinds, coalesce(sum(n), 0)::INTEGER AS total, coalesce(sum(n) FILTER (lower(x) IN (${list(MISSING_TEXT)})), 0)::INTEGER AS missing FROM ${values(table, column, where)}`)
  // Spellings are only merged in columns of repeated categories, never in names or notes.
  let groups: Value[][] = []
  if (Number(s.kinds) <= 200 && Number(s.kinds) * 2 <= Number(s.total)) {
    const found = new Map<string, Value[]>()
    for (const r of await all(`SELECT x, n::INTEGER AS n FROM ${values(table, column, where)} WHERE length(x) > 2 ORDER BY n DESC, x`)) {
      const key = String(r.x).toLowerCase()
      found.set(key, [...(found.get(key) ?? []), { v: String(r.x), n: Number(r.n) }])
    }
    // Keep the commonest spelling, but prefer Mumbai to mumbai or MUMBAI: it's what people type.
    const mixed = (v: string) => v !== v.toLowerCase() && v !== v.toUpperCase()
    groups = [...found.values()].filter((g) => g.length > 1).map((g) => [...g].sort((a, b) => Number(mixed(b.v)) - Number(mixed(a.v)) || b.n - a.n))
  }
  const [{ spaced }] = await all(`SELECT count(*)::INTEGER AS spaced FROM ${table} WHERE ${quoted(column)} <> ${TRIM(quoted(column))} AND NOT contains(${quoted(column)}, chr(10)) AND trim(${quoted(column)}) <> ''${where && ` AND ${where}`}`)
  if (!groups.length && !Number(spaced) && !Number(s.missing)) return null
  const swaps = groups.flatMap((g) => g.slice(1).map((v) => `${text(v.v)} THEN ${text(g[0].v)}`))
  const said = [
    groups.length && `Matched ${plural(groups.length, 'spelling')} that differed only by capitals, such as “${groups[0][1].v}” to “${groups[0][0].v}”.`,
    Number(spaced) && `Removed extra spaces from ${plural(Number(spaced), 'value')}.`,
    Number(s.missing) && `${plural(Number(s.missing), 'value')} such as “N/A” or “-” became blank.`,
  ].filter(Boolean)
  return { id: `c:${column}`, kind: 'text', column, text: said.join(' '), chosen: 0, options: [{ label: 'Tidy', sql: (x) => `CASE WHEN lower(${x}) IN (${list(MISSING_TEXT)}) THEN NULL ${swaps.map((w) => `WHEN ${x} = ${w}`).join(' ')} ELSE CASE WHEN contains(${quoted(column)}, chr(10)) THEN ${quoted(column)} ELSE ${x} END END` }] }
}

/** ', for example ₹1,431.00 became 1431', or nothing when the text looks the same. */
async function examples(all: Query, table: string, column: string, where: string, sql: Option['sql'], ok: string): Promise<string> {
  const rows = await all(`SELECT x, CAST(${sql('x')} AS VARCHAR) AS y FROM ${values(table, column, where)} WHERE NOT ${MISS} AND ${ok} ORDER BY n DESC, x LIMIT 20`)
  const short = (y: unknown) => String(y).replace(/\.0$/, '').replace(/ 00:00:00$/, '')
  const r = rows.find((q) => q.y !== null && String(q.x) !== short(q.y))
  return r ? `, for example ${r.x} became ${short(r.y)}` : ''
}

/** Do the headings look like a row of data? A text heading above numbers or dates is proof that they are real. */
export function headingsLookLikeData(heads: { name: string; type: string; repeats: boolean }[]): boolean {
  const isData = (h: string) => /^[+-]?[\d.,]*\d%?$/.test(h) || /^\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}\b/.test(h)
  const isYear = (h: string) => /^(1[89]|2[01])\d\d$/.test(h)
  let signs = 0
  for (const { name, type } of heads) {
    const h = name.trim().replace(/_\d+$/, '') // DuckDB numbers repeated headings
    if (type !== 'VARCHAR') {
      if (isYear(h)) continue // years are often real headings
      if (!isData(h) && !/^column\d+$/.test(h)) return false
      if (isData(h)) signs++
    }
  }
  // A heading such as "climbing" can also be a value, so one or two repeats prove nothing.
  const texts = heads.filter((h) => h.type === 'VARCHAR')
  return signs > 0 || (texts.length > 0 && texts.filter((h) => h.repeats).length * 2 >= texts.length)
}

export function headingFix(row: string[], chosen: number | null): Fix {
  const shown = row.join(', ')
  return {
    id: 'heading', kind: 'heading', chosen, options: [{ label: 'It is data', sql: () => '' }],
    text: chosen === null ? `Is the first row (${shown.length > 60 ? `${shown.slice(0, 60)}…` : shown}) data? It was used as the headings.` : 'The first row was kept as data, so the columns were numbered.',
  }
}

export function titleNote(lines: string[]): Fix {
  return { id: 'title', kind: 'title', text: `Skipped ${plural(lines.length, 'line')} above the headings: “${lines.join('”, “').slice(0, 80)}”.`, options: [], chosen: 0 }
}

/** The query that rebuilds the tidied table from the original. */
export function buildSql(plan: Plan, from: string): string {
  const on = plan.fixes.flatMap((f) => (f.chosen !== null && f.options[f.chosen] ? [{ kind: f.kind, column: f.column, sql: f.options[f.chosen].sql }] : []))
  const columns = plan.columns.map((c) => {
    const f = on.find((o) => o.column === c)
    return f ? `${f.sql(TRIM(quoted(c)))} AS ${quoted(c)}` : quoted(c)
  })
  const total = on.find((f) => f.kind === 'total')
  const once = on.some((f) => f.kind === 'duplicate') ? ` QUALIFY row_number() OVER (PARTITION BY ${plan.columns.map(quoted).join(', ')} ORDER BY rowid) = 1` : ''
  return `SELECT ${columns.join(', ')} FROM ${from}${total ? ` WHERE ${total.sql('')}` : ''}${once} ORDER BY rowid`
}
