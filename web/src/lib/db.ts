import * as duckdb from '@duckdb/duckdb-wasm'
import ehWorker from '@duckdb/duckdb-wasm/dist/duckdb-browser-eh.worker.js?url'
import mvpWorker from '@duckdb/duckdb-wasm/dist/duckdb-browser-mvp.worker.js?url'
import ehWasm from '@duckdb/duckdb-wasm/dist/duckdb-eh.wasm?url'
import mvpWasm from '@duckdb/duckdb-wasm/dist/duckdb-mvp.wasm?url'
import { columnNames, findHeader, tableName, toCsv, toUtf8, trimSheet, type Cell } from './files'
import { ident } from './prompt'
import { analyse, buildSql, headingFix, headingsLookLikeData, titleNote, type Fix, type Plan } from './clean'

export type Column = { name: string; type: string }
export type Table = { name: string; columns: Column[]; rowCount: number; preview: (string | null)[][]; fixes: Fix[] }
export type Result = { columns: Column[]; rows: (string | null)[][]; truncated: boolean }

export const MAX_ROWS = 5000
export const TYPES = ['VARCHAR', 'BIGINT', 'DOUBLE', 'DATE', 'TIMESTAMP', 'BOOLEAN']

let ready: Promise<{ db: duckdb.AsyncDuckDB; con: duckdb.AsyncDuckDBConnection; reserved: Set<string> }> | null = null

function open() {
  ready ??= (async () => {
    const bundle = await duckdb.selectBundle({
      mvp: { mainModule: mvpWasm, mainWorker: mvpWorker },
      eh: { mainModule: ehWasm, mainWorker: ehWorker },
    })
    const db = new duckdb.AsyncDuckDB(new duckdb.VoidLogger(), new Worker(bundle.mainWorker!))
    await db.instantiate(bundle.mainModule)
    const con = await db.connect()
    await con.query('CREATE SCHEMA kept') // files as they were opened, so tidying can be undone
    const words = await con.query("SELECT keyword_name AS w FROM duckdb_keywords() WHERE keyword_category <> 'unreserved'")
    return { db, con, reserved: new Set(words.toArray().map((r) => String(r.w))) }
  })()
  return ready
}

export async function all(sql: string): Promise<Record<string, unknown>[]> {
  return (await (await open()).con.query(sql)).toArray()
}

export const QUERY_SECONDS = 20

/** Like all(), but stops a query that runs too long. query() can't be interrupted; send() works in small steps, so it can. */
async function allInTime(sql: string): Promise<Record<string, unknown>[]> {
  const { con } = await open()
  let late = false
  const timer = setTimeout(() => { late = true; void con.cancelSent().catch(() => {}) }, QUERY_SECONDS * 1000)
  try {
    const rows: Record<string, unknown>[] = []
    for await (const batch of await con.send(sql)) {
      rows.push(...batch.toArray())
      if (late) break
    }
    if (late) throw new Error('late')
    return rows
  } catch (e) {
    throw late ? new Error(`This query was stopped because it took longer than ${QUERY_SECONDS} seconds.`) : e
  } finally {
    clearTimeout(timer)
  }
}

const text = (s: string) => `'${s.replaceAll("'", "''")}'`
const quoted = (s: string) => `"${s.replaceAll('"', '""')}"`

/** The commonest short values in a text column. Must match sample_values in training/t2s.py. */
async function sampleValues(table: string, column: string): Promise<string[]> {
  const rows = await all(`SELECT v FROM (SELECT CAST(${quoted(column)} AS VARCHAR) AS v FROM ${quoted(table)}) WHERE length(trim(v)) BETWEEN 1 AND 25 AND NOT regexp_matches(v, '[\\n\\r]|\\*/') GROUP BY v ORDER BY count(*) DESC, v LIMIT 3`)
  return rows.map((r) => String(r.v))
}

/** Describe the tables to the model. Very wide data leaves out the sample values so it still fits. */
export async function schemaText(): Promise<string> {
  const full = await describe(true)
  return full.length > 8000 ? describe(false) : full
}

async function describe(values: boolean): Promise<string> {
  const { reserved } = await open()
  const tables = new Map<string, string[]>()
  const rows = await all("SELECT table_name AS t, column_name AS c, data_type AS d FROM duckdb_columns() WHERE database_name = current_database() AND schema_name = 'main' AND NOT internal ORDER BY table_oid, column_index")
  for (const { t, c, d } of rows) {
    const list = tables.get(String(t)) ?? []
    const shown = values && d === 'VARCHAR' ? await sampleValues(String(t), String(c)) : []
    list.push(`${ident(String(c), reserved)} ${d}${shown.length ? ` /* ${shown.join(', ')} */` : ''}`)
    tables.set(String(t), list)
  }
  return [...tables].map(([t, cols]) => `CREATE TABLE ${ident(t, reserved)}(${cols.join(', ')});`).join('\n')
}

export async function listTables(): Promise<Table[]> {
  const names = (await all("SELECT table_name AS t FROM duckdb_tables() WHERE database_name = current_database() AND schema_name = 'main' AND NOT internal ORDER BY table_oid")).map((r) => String(r.t))
  const out: Table[] = []
  for (const name of names) {
    const r = await select(`SELECT * FROM ${quoted(name)} LIMIT 5`)
    const [{ n }] = await all(`SELECT count(*)::INTEGER AS n FROM ${quoted(name)}`)
    out.push({ name, columns: r.columns, rowCount: Number(n), preview: r.rows, fixes: plans.get(name)?.fixes ?? [] })
  }
  return out
}

export async function clearTables() {
  for (const { t } of await all("SELECT table_name AS t FROM duckdb_tables() WHERE database_name = current_database() AND schema_name = 'main' AND NOT internal")) {
    await dropTable(String(t))
  }
}

export async function dropTable(name: string) {
  await all(`DROP TABLE main.${quoted(name)}`)
  await all(`DROP TABLE IF EXISTS kept.${quoted(name)}`)
  plans.delete(name)
  sources.delete(name)
}

/** Run one read-only query. Values come back as text so no digits are lost. */
export async function select(sql: string): Promise<Result> {
  const query = sql.trim().replace(/;\s*$/, '')
  if (!/^\s*(select|with|from)\b/i.test(query)) throw new Error('Only SELECT queries can be run here.')
  const info = await all(`DESCRIBE ${query}`)
  const columns = info.map((r) => ({ name: String(r.column_name), type: String(r.column_type) }))
  const alias = columns.map((_, i) => `c${i}`)
  const rows = await allInTime(`SELECT ${alias.map((a) => `CAST(${a} AS VARCHAR) AS ${a}`).join(', ')} FROM (\n${query}\n) AS q(${alias.join(', ')}) LIMIT ${MAX_ROWS + 1}`)
  return {
    columns,
    rows: rows.slice(0, MAX_ROWS).map((r) => alias.map((a) => (r[a] === null || r[a] === undefined ? null : String(r[a])))),
    truncated: rows.length > MAX_ROWS,
  }
}

const plans = new Map<string, Plan>()
/** Files whose first row might be data, kept so they can be read again the other way. */
const sources = new Map<string, { data: Uint8Array; notes: Fix[] }>()

/** Tidy a newly opened table, keeping the original so each change can be undone. */
async function tidyValues(name: string, notes: Fix[]) {
  const plan = await analyse(all, `main.${quoted(name)}`)
  plan.fixes.unshift(...notes)
  if (!plan.fixes.length) return
  plans.set(name, plan)
  if (plan.fixes.length === notes.length) return
  await all(`CREATE TABLE kept.${quoted(name)} AS SELECT * FROM main.${quoted(name)} ORDER BY rowid`)
  await rebuild(name)
}

async function rebuild(name: string) {
  const plan = plans.get(name)!
  await all(`CREATE OR REPLACE TABLE main.${quoted(name)} AS ${buildSql(plan, `kept.${quoted(name)}`)}`)
  for (const [column, type] of plan.types) await setType(name, column, type).catch(() => plan.types.delete(column))
}

/** Turn one change on or off. `choice` picks between readings, such as day first or month first. */
export async function setFix(table: string, id: string, choice: number | null) {
  const fix = plans.get(table)?.fixes.find((f) => f.id === id)
  if (!fix) return
  const source = sources.get(table)
  if (id === 'heading' && source) {
    const read = (header: boolean) => importCsv(source.data, table, source.notes, header)
    await dropTable(table)
    return read(choice === null).catch(async (e) => { await read(choice !== null); throw e }) // keep the old table if this fails
  }
  const before = fix.chosen
  fix.chosen = choice
  try { await rebuild(table) } catch (e) { fix.chosen = before; throw e }
}

/** Columns DuckDB would read in a way that loses information: 007 as 7, or 03/04/2025 as a guess. */
async function keepAsText(read: string): Promise<string[]> {
  const auto = await all(`DESCRIBE SELECT * FROM ${read})`)
  const raw = await all(`DESCRIBE SELECT * FROM ${read}, all_varchar = true)`)
  const checks = auto.flatMap((r, i) => {
    const type = String(r.column_type)
    const test = /INT|DOUBLE|DECIMAL/.test(type) ? '^\\s*[+-]?0[0-9]' : /^(DATE|TIMESTAMP)/.test(type) ? '^\\s*[0-9]{1,2}[/.-][0-9]{1,2}[/.-][0-9]{2}' : null
    return test && raw[i] ? [{ name: String(r.column_name), sql: `coalesce(bool_or(regexp_matches(${quoted(String(raw[i].column_name))}, '${test}')), false)` }] : []
  })
  if (!checks.length) return []
  const [found] = await all(`SELECT ${checks.map((c, i) => `${c.sql} AS c${i}`).join(', ')} FROM ${read}, all_varchar = true)`)
  return checks.filter((_, i) => found[`c${i}`]).map((c) => c.name)
}

class NoData extends Error {}

async function importCsv(data: Uint8Array, name: string, notes: Fix[] = [], header = true, checkHeadings = true) {
  const { db } = await open()
  if (!new TextDecoder().decode(toUtf8(data.subarray(0, 4096))).replace(/[\s,;]/g, '')) throw new NoData('This file is empty.')
  const file = `import_${Date.now()}_${Math.random().toString(36).slice(2)}.csv`
  await db.registerFileBuffer(file, toUtf8(data).slice()) // a copy, because DuckDB takes the memory it is given
  try {
    // A row with missing cells can make DuckDB see one wide column, and stray quotes can stop it. Fill the gaps instead.
    let read = `read_csv(${text(file)}, header = ${header}, sample_size = -1`
    const seen = await all(`DESCRIBE SELECT * FROM ${read})`).catch(() => [])
    if (!seen.length || (seen.length === 1 && /[,;\t|]/.test(String(seen[0].column_name)))) read += ', null_padding = true, strict_mode = false'
    const asText = await keepAsText(read)
    const types = asText.length ? `, types = {${asText.map((c) => `${text(c)}: 'VARCHAR'`).join(', ')}}` : ''
    await all(`CREATE TABLE ${quoted(name)} AS SELECT * FROM ${read}${types})`)
    const [{ n }] = await all(`SELECT count(*)::INTEGER AS n FROM ${quoted(name)}`)
    if (!Number(n)) {
      await all(`DROP TABLE ${quoted(name)}`)
      throw new NoData('This file has only one row, so there is no data under the headings.')
    }
    const shown = [...notes]
    if (!header) {
      const cols = await all(`DESCRIBE ${quoted(name)}`)
      for (const [i, c] of cols.entries()) await all(`ALTER TABLE ${quoted(name)} RENAME ${quoted(String(c.column_name))} TO ${quoted(`column_${i + 1}`)}`)
      shown.unshift(headingFix([], 0))
    } else if (checkHeadings) {
      const heads = await readHeadings(name)
      if (headingsLookLikeData(heads)) shown.unshift(headingFix(heads.map((h) => h.name), null))
    }
    if (shown[0]?.id === 'heading') sources.set(name, { data, notes })
    await tidyColumns(name)
    await tidyValues(name, shown)
  } catch (e) {
    if (e instanceof NoData) throw e
    throw new Error(`Couldn't read this as a table. ${firstLine(e)}`)
  } finally {
    await db.dropFile(file)
  }
}

/** Each heading as written in the file, its column's type, and whether it is also a value in that column. */
async function readHeadings(table: string) {
  const cols = (await all(`DESCRIBE ${quoted(table)}`)).map((r) => ({ name: String(r.column_name), type: String(r.column_type) }))
  const [found] = await all(`SELECT ${cols.map((c, i) => `${c.type === 'VARCHAR' ? `coalesce(bool_or(${quoted(c.name)} = ${text(c.name)}), false)` : 'false'} AS c${i}`).join(', ')} FROM ${quoted(table)}`)
  return cols.map((c, i) => ({ ...c, repeats: Boolean(found[`c${i}`]) }))
}

export async function addCsvText(csv: string, name: string, notes: Fix[] = [], checkHeadings = true) {
  await importCsv(new TextEncoder().encode(csv), name, notes, true, checkHeadings)
}

async function names() {
  return (await all("SELECT table_name AS t FROM duckdb_tables() WHERE database_name = current_database() AND schema_name = 'main' AND NOT internal")).map((r) => String(r.t))
}

async function tidyColumns(table: string) {
  const { reserved } = await open()
  const old = (await all(`DESCRIBE ${quoted(table)}`)).map((r) => String(r.column_name))
  const tidy = columnNames(old, reserved)
  // Two steps, so swapping "A" for "a" or for another column's old name can't clash.
  for (const [i, name] of old.entries()) if (name !== tidy[i]) await all(`ALTER TABLE ${quoted(table)} RENAME ${quoted(name)} TO ${quoted(`__tidy_${i}`)}`)
  for (const [i, name] of old.entries()) if (name !== tidy[i]) await all(`ALTER TABLE ${quoted(table)} RENAME ${quoted(`__tidy_${i}`)} TO ${quoted(tidy[i])}`)
}

async function copyDuckDb(file: File) {
  const { db } = await open()
  const path = `attach_${Date.now()}.db`
  await db.registerFileBuffer(path, new Uint8Array(await file.arrayBuffer()))
  try {
    await all(`ATTACH ${text(path)} AS src (READ_ONLY)`).catch((e) => {
      throw /version number/i.test(String(e)) ? new Error('This file was made by a newer version of DuckDB. Export the tables as CSV and open those instead.') : e
    })
    try {
      const tables = await all("SELECT schema_name AS s, table_name AS t FROM duckdb_tables() WHERE database_name = 'src' ORDER BY table_oid")
      if (!tables.length) throw new Error('This database has no tables.')
      for (const { s, t } of tables) {
        const name = tableName(String(t), await names())
        await all(`CREATE TABLE memory.main.${quoted(name)} AS SELECT * FROM src.${quoted(String(s))}.${quoted(String(t))}`)
        await tidyColumns(name)
      }
    } finally {
      await all('DETACH src')
    }
  } finally {
    await db.dropFile(path)
  }
}

async function copySqlite(file: File) {
  const [{ default: initSqlJs }, { default: wasm }] = await Promise.all([import('sql.js'), import('sql.js/dist/sql-wasm-browser.wasm?url')])
  const SQL = await initSqlJs({ locateFile: () => wasm })
  const lite = new SQL.Database(new Uint8Array(await file.arrayBuffer()))
  try {
    const found = lite.exec("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY rowid")[0]
    if (!found) throw new Error('This database has no tables.')
    for (const [t] of found.values) {
      const rows = lite.exec(`SELECT * FROM ${quoted(String(t))}`)[0]
      if (!rows) continue // an empty table has nothing to ask about
      const cells = rows.values.map((r) => r.map((v) => (v instanceof Uint8Array ? null : v)))
      await addCsvText(toCsv([rows.columns, ...cells]), tableName(String(t), await names()), [], false)
    }
  } finally {
    lite.close()
  }
}

/** Load one file. Each sheet or database table becomes its own table. */
export async function addFile(file: File) {
  const ext = file.name.split('.').pop()?.toLowerCase() ?? ''
  if (['csv', 'tsv', 'txt'].includes(ext)) {
    await importCsv(new Uint8Array(await file.arrayBuffer()), tableName(file.name, await names()))
  } else if (ext === 'xlsx') {
    const { default: readXlsx } = await import('read-excel-file/browser')
    const sheets = (await readXlsx(file)) as unknown as { sheet: string; data: Cell[][] }[]
    const filled = sheets.map((s) => ({ ...s, ...findHeader(trimSheet(s.data)) })).filter((s) => s.data.length > 1)
    if (!filled.length) throw new Error('No sheet in this file has a header row and data.')
    for (const s of filled) await addCsvText(toCsv(s.data), tableName(filled.length > 1 ? s.sheet : file.name, await names()), s.skipped.length ? [titleNote(s.skipped)] : [])
  } else if (['db', 'sqlite', 'sqlite3', 'duckdb'].includes(ext)) {
    const head = new TextDecoder().decode(await file.slice(0, 15).arrayBuffer())
    await (head === 'SQLite format 3' ? copySqlite(file) : copyDuckDb(file))
  } else if (ext === 'xls') {
    throw new Error('Old .xls files are not supported. Open it in Excel and save it as .xlsx.')
  } else {
    throw new Error('Use a CSV, Excel (.xlsx), SQLite or DuckDB file.')
  }
}

/** Change a column's type, but only if every value survives. */
export async function changeType(table: string, column: string, type: string) {
  if (!TYPES.includes(type)) throw new Error('Unknown type')
  await setType(table, column, type)
  plans.get(table)?.types.set(column, type)
}

async function setType(table: string, column: string, type: string) {
  const c = quoted(column)
  const [{ n }] = await all(`SELECT count(*)::INTEGER AS n FROM ${quoted(table)} WHERE ${c} IS NOT NULL AND TRY_CAST(${c} AS ${type}) IS NULL`)
  if (Number(n)) throw new Error(`${Number(n).toLocaleString()} value${Number(n) === 1 ? '' : 's'} in "${column}" can't be read that way, so nothing was changed.`)
  await all(`ALTER TABLE ${quoted(table)} ALTER ${c} TYPE ${type}`)
}

export function firstLine(e: unknown): string {
  return (e instanceof Error ? e.message : String(e)).split('\n')[0]
}
