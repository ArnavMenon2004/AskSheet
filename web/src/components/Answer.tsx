import { motion } from 'motion/react'
import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { columnTitle, hasOwnOrder, pickChart } from '../lib/chart'
import type { Result, Table } from '../lib/db'
import { toCsv } from '../lib/files'
import { currencies, formatters, moneyColumns, setsOrder, sortRows, type Sort } from '../lib/format'
import { columnsUsed, isNotHere } from '../lib/used'
import { Rise } from './effects'
import ResultChart from './ResultChart'
import ResultTable from './ResultTable'

export type Entry = { id: number; question: string; sql: string; result: Result | null; error: string | null; by: 'example' | 'model' | 'you'; note?: string }

function save(result: Result) {
  const url = URL.createObjectURL(new Blob([toCsv([result.columns.map((c) => c.name), ...result.rows])], { type: 'text/csv' }))
  Object.assign(document.createElement('a'), { href: url, download: 'answer.csv' }).click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export default function Answer({ entry, tables, onRun }: { entry: Entry; tables: Table[]; onRun: ((sql: string) => void) | null }) {
  const [sql, setSql] = useState(entry.sql)
  const [copied, setCopied] = useState(false)
  const box = useRef<HTMLTextAreaElement>(null)
  const { error } = entry
  const missing = isNotHere(entry.sql)
  const result = missing ? null : entry.result
  const used = missing || !result ? [] : columnsUsed(entry.sql, tables)
  const source = { example: 'Ready-made example', model: 'Written by the AI. Check the SQL before relying on the answer.', you: 'You edited this SQL' }[entry.by]

  // Fit the box to the query. Newer browsers do this themselves (field-sizing in index.css).
  useLayoutEffect(() => {
    if (CSS.supports('field-sizing', 'content')) return
    const fit = () => { const el = box.current; if (el) { el.style.height = 'auto'; el.style.height = `${el.scrollHeight + 2}px` } }
    fit()
    addEventListener('resize', fit)
    return () => removeEventListener('resize', fit)
  }, [sql])

  return (
    <article className="space-y-6">
      <section className="card">
        <h2 className="text-balance text-2xl font-extrabold leading-tight tracking-tight sm:text-3xl">{entry.question}</h2>
        <p className="mt-1 text-sm text-soft">{source}{entry.note && ` ${entry.note}`}</p>

        <div className="mt-6">
          {missing && <p className="rounded-md bg-bg p-5">This doesn't seem to be in your data. If it is, try asking with the column's name.</p>}
          {error && <p role="alert" className="rounded-md bg-bg p-5 text-bad"><strong>This query didn't run.</strong> {error}</p>}
          {result && !result.rows.length && <p className="rounded-md bg-bg p-5">No rows matched. The question may use a word or spelling that isn't in your data, so check the SQL below.</p>}
          {result && result.rows.length > 0 && <Values result={result} sql={entry.sql} tables={tables} />}
        </div>

        {used.length > 0 && (
          <p className="mt-6 max-w-prose break-words">
            <strong className="font-semibold">Columns used:</strong> {used.join(', ')}.
            {entry.by === 'model' && <span className="text-soft"> If that isn't what you asked about, the answer may not be in your data.</span>}
          </p>
        )}
      </section>

      {entry.sql && (
        <section className="card">
          <label htmlFor="sql" className="text-lg font-bold">SQL</label>
          <motion.div layoutId="sql" layout="position" transition={{ duration: 0.25, ease: 'easeOut' }} className="mt-2">
            <textarea ref={box} id="sql" spellCheck={false} rows={1} value={sql} readOnly={!onRun} onChange={(e) => setSql(e.target.value)} className="fit block w-full resize-none rounded-md border border-line bg-field p-3 font-mono text-base" />
          </motion.div>
          <div className="mt-3 flex flex-wrap gap-3">
            {onRun && <button className="btn-line" disabled={sql.trim() === entry.sql.trim()} onClick={() => onRun(sql)}>Run edited SQL</button>}
            <button className="btn-line" onClick={async () => { await navigator.clipboard.writeText(sql); setCopied(true); setTimeout(() => setCopied(false), 1500) }}>{copied ? 'Copied' : 'Copy SQL'}</button>
            {result && result.rows.length > 0 && <button className="btn-line" onClick={() => save(result)}>Download result</button>}
          </div>
        </section>
      )}
    </article>
  )
}

const SORTS: Record<Sort, string> = { high: 'Highest first', low: 'Lowest first', query: 'Original order' }

/** One big value, or a chart and table of the same rows. */
function Values({ result, sql, tables }: { result: Result; sql: string; tables: Table[] }) {
  const spec = useMemo(() => pickChart(result), [result])
  const bars = spec?.type === 'bar'
  const [view, setView] = useState<'chart' | 'table'>('chart')
  const [sort, setSort] = useState<Sort>(() => (bars && !setsOrder(sql) && !hasOwnOrder(result, spec.label) ? 'high' : 'query'))
  const symbols = useMemo(() => currencies(sql, result, moneyColumns(tables)), [sql, result, tables])
  const formats = useMemo(() => formatters(result, symbols), [result, symbols])
  const rows = useMemo(() => (bars ? sortRows(result.rows, spec.value, sort) : result.rows), [bars, result, spec, sort])

  if (result.rows.length === 1 && result.columns.length === 1) {
    return (
      <Rise ms={160}>
        <p className="break-words text-5xl font-extrabold tracking-tight sm:text-7xl">{formats[0](result.rows[0][0])}</p>
        <p className="mt-1 text-soft">{columnTitle(result.columns[0].name)}</p>
      </Rise>
    )
  }
  if (!spec) return <ResultTable result={result} rows={rows} formats={formats} />
  const pane = (v: typeof view) => ({ inert: view !== v, className: `min-w-0 [grid-area:1/1] transition-[opacity,visibility] duration-200 ${view === v ? '' : 'invisible opacity-0'}` })
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-x-5">
        <div className="flex gap-5" role="group" aria-label="View">
          {(['chart', 'table'] as const).map((v) => (
            <button key={v} aria-pressed={view === v} onClick={() => setView(v)} className={`relative min-h-11 font-semibold transition-colors ${view === v ? '' : 'text-soft hover:text-ink'}`}>
              {v === 'chart' ? 'Chart' : 'Table'}
              {view === v && <motion.span layoutId="view" aria-hidden="true" transition={{ duration: 0.2, ease: 'easeOut' }} className="absolute inset-x-0 bottom-0 h-[3px] bg-mark" />}
            </button>
          ))}
        </div>
        {bars && (
          <button className="flex min-h-11 items-center gap-2 text-sm font-semibold underline underline-offset-4" aria-label={`Order: ${SORTS[sort]}. Change to ${SORTS[sort === 'high' ? 'low' : 'high']}`} onClick={() => setSort(sort === 'high' ? 'low' : 'high')}>
            {SORTS[sort]}
            <svg aria-hidden="true" viewBox="0 0 16 16" className={`size-4 transition-transform duration-200 ${sort === 'low' ? 'rotate-180' : ''}`} fill="none" stroke="currentColor" strokeWidth="2"><path d="M8 2v11M3.5 9 8 13.5 12.5 9" /></svg>
          </button>
        )}
      </div>
      {/* Both views share one space, so switching between them never changes the height. */}
      <div className="grid">
        <div {...pane('chart')}><ResultChart result={result} rows={rows} spec={spec} formats={formats} symbol={symbols[spec.value]} /></div>
        <div {...pane('table')}><ResultTable result={result} rows={rows} formats={formats} /></div>
      </div>
    </>
  )
}
