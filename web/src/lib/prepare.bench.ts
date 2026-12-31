// Opens the benchmark spreadsheets with the website's own code and saves what the AI would see.
// Run through benchmarks/score_spreadsheets.py, which sets T2S_GROUP.
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { it, vi } from 'vitest'

vi.mock('@duckdb/duckdb-wasm', async () => (await import('./duckdb-node')).nodeDuckDb())
vi.mock('read-excel-file/browser', () => import('read-excel-file/node'))
vi.stubGlobal('Worker', class {})
const { addFile, clearTables, listTables, schemaText, setFix, all } = await import('./db')

const group = process.env.T2S_GROUP!
const root = new URL(`../../../${process.env.T2S_ROOT ?? 'benchmarks/spreadsheets'}/`, import.meta.url)
// T2S_SHARD=1/4 does every fourth file, so several runs can share the work.
const [shard, shards] = (process.env.T2S_SHARD ?? '0/1').split('/').map(Number)
const modes = (process.env.T2S_MODES ?? 'tidied,original').split(',')
const only = process.env.T2S_FILE

it('prepares the spreadsheets', async () => {
  mkdirSync(new URL('prepared/', root), { recursive: true })
  const dates = JSON.parse(existsSync(new URL('date_choices.json', root)) ? readFileSync(new URL('date_choices.json', root), 'utf8') : '{}')
  for (const name of readdirSync(new URL(`${group}/`, root)).filter((f, i) => (!only || f === only) && i % shards === shard)) {
    const out: Record<string, unknown> = {}
    const data = readFileSync(new URL(`${group}/${name}`, root))
    try {
    for (const mode of modes) {
      await clearTables()
      const file = new File([data], name)
      // The Node Excel reader takes a buffer, not a File.
      await addFile(name.endsWith('.xlsx') ? Object.assign(Buffer.from(data), { name, arrayBuffer: () => file.arrayBuffer() }) as unknown as File : file)
      for (const t of await listTables()) for (const f of t.fixes) {
        if (!f.options.length) continue
        if (mode === 'original') await setFix(t.name, f.id, null)
        else if (f.kind === 'date' && f.chosen === null && dates[name] !== undefined) await setFix(t.name, f.id, dates[name])
      }
      const tables = []
      for (const t of await listTables()) {
        const cols = t.columns.map((c) => `CAST("${c.name}" AS VARCHAR) AS "${c.name}"`).join(', ')
        const rows = (await all(`SELECT ${cols} FROM "${t.name}"`)).map((r) => t.columns.map((c) => r[c.name] ?? null))
        tables.push({ name: t.name, columns: t.columns, rows, fixes: t.fixes.map((f) => ({ column: f.column, kind: f.kind, text: f.text, on: f.chosen !== null })) })
      }
      out[mode] = { schema: await schemaText(), tables }
    }
    writeFileSync(new URL(`prepared/${group}-${name}.json`, root), JSON.stringify(out))
    } catch (e) {
      if (!process.env.T2S_ROOT) throw e
      console.log(`SKIPPED ${name}: ${e}`)
    }
  }
}, 300_000)
