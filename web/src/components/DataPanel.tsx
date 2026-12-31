import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { formatCell } from '../lib/chart'
import type { Fix } from '../lib/clean'
import { TYPES, type Table } from '../lib/db'
import { isUndone } from '../lib/format'
import { Collapse } from './effects'

const LABELS: Record<string, string> = { VARCHAR: 'Text', BIGINT: 'Whole number', INTEGER: 'Whole number (small)', DOUBLE: 'Number', DATE: 'Date', TIMESTAMP: 'Date and time', BOOLEAN: 'Yes / no' }

type Props = {
  tables: Table[]
  sample: boolean
  schema: string | null
  busy: boolean
  error: string | null
  onSample: () => void
  onSchema: (text: string) => void
  onRemove: (table: string) => void
  onType: (table: string, column: string, type: string) => void
  onFix: (table: string, id: string, choice: number | null) => void
}

export default function DataPanel(p: Props) {
  const [paste, setPaste] = useState(false)
  const [text, setText] = useState('')
  const [flash, setFlash] = useState<string | null>(null) // the row an Undo just changed, as "table/column"
  useEffect(() => {
    if (!flash) return
    const t = setTimeout(() => setFlash(null), 1400)
    return () => clearTimeout(t)
  }, [flash])
  return (
    <aside className="self-start rounded-lg border border-side-line bg-side p-5 text-ink">
      <h2 className="text-xl font-extrabold tracking-tight">{p.schema ? 'Your table structure' : p.sample ? 'Sample data' : 'Your data'}</h2>
      <p className="mt-1">{p.schema ? 'You get SQL to copy. Nothing is run.' : p.sample ? 'A made-up shop, so you can try it out.' : 'It stays on this device and is gone when you close the tab.'}</p>

      {p.error && <p role="alert" className="mt-3 font-semibold text-bad">{p.error}</p>}

      <div className="mt-4 space-y-5">
        {p.schema && <pre className="max-h-80 overflow-auto whitespace-pre-wrap border-y border-side-line py-3 font-mono text-sm">{p.schema}</pre>}
        {p.tables.map((t) => (
          <section key={t.name} className="border-t border-side-line pt-3">
            <div className="flex items-baseline justify-between gap-3">
              <h3 className="break-words text-lg font-bold">{t.name}</h3>
              <span className={`flash shrink-0 text-sm ${flash === `${t.name}/` ? 'flash-on' : ''}`}>{t.rowCount.toLocaleString()} rows</span>
            </div>
            <Changes fixes={t.fixes} busy={p.busy} onFix={(f, choice) => { setFlash(`${t.name}/${f.column ?? ''}`); p.onFix(t.name, f.id, choice) }} />
            <ul className="mt-1 text-[15px]">
              {t.columns.map((c, i) => (
                <li key={c.name} className={`flash flex items-center justify-between gap-3 ${flash === `${t.name}/${c.name}` ? 'flash-on' : ''}`}>
                  <span className="truncate" title={`${c.name}, for example ${t.preview.map((r) => formatCell(r[i], c.type, c.name)).slice(0, 3).join(', ')}`}>{c.name}</span>
                  {p.sample ? <span className="shrink-0 text-sm">{LABELS[c.type] ?? c.type}</span> : (
                    <select aria-label={`Type of ${c.name}`} value={c.type} onChange={(e) => p.onType(t.name, c.name, e.target.value)} className="min-h-8 shrink-0 rounded bg-transparent text-right text-sm">
                      {[...new Set([c.type, ...TYPES])].map((ty) => <option key={ty} value={ty} className="bg-field text-ink">{LABELS[ty] ?? ty}</option>)}
                    </select>
                  )}
                </li>
              ))}
            </ul>
            <details className="mt-1">
              <summary className="min-h-9 content-center text-sm font-semibold">First rows</summary>
              <div className="overflow-x-auto"><table className="text-sm"><thead><tr>{t.columns.map((c) => <th key={c.name} className="whitespace-nowrap pr-4 text-left">{c.name}</th>)}</tr></thead>
                <tbody>{t.preview.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j} className="whitespace-nowrap py-0.5 pr-4">{formatCell(v, t.columns[j].type, t.columns[j].name)}</td>)}</tr>)}</tbody></table></div>
            </details>
            {!p.sample && <button className="min-h-9 text-sm font-semibold underline" onClick={() => p.onRemove(t.name)}>Remove table</button>}
          </section>
        ))}
      </div>

      <div className="mt-5 border-t border-side-line pt-4">
        {!paste ? <button className="min-h-11 text-left font-semibold underline" onClick={() => setPaste(true)}>Using MySQL or PostgreSQL? Paste your table structure</button> : (
          <form onSubmit={(e) => { e.preventDefault(); p.onSchema(text) }}>
            <label htmlFor="schema" className="font-semibold">Your CREATE TABLE statements</label>
            <textarea id="schema" value={text} onChange={(e) => setText(e.target.value)} rows={6} spellCheck={false} placeholder="CREATE TABLE orders (id INT, total DECIMAL);" className="mt-2 w-full rounded-md bg-field p-3 font-mono text-base" />
            <p className="mt-1 text-sm">The SQL is written for DuckDB, so dates and some functions may need small changes.</p>
            <div className="mt-3 flex gap-3"><button className="btn-solid">Use this</button><button type="button" className="btn" onClick={() => setPaste(false)}>Cancel</button></div>
          </form>
        )}
        {(!p.sample || p.schema) && <button className="min-h-11 font-semibold underline" onClick={p.onSample}>Go back to the sample data</button>}
      </div>
    </aside>
  )
}

/** What was tidied when the file opened, with a way to undo each change. Questions come first. */
function Changes({ fixes, busy, onFix }: { fixes: Fix[]; busy: boolean; onFix: (fix: Fix, choice: number | null) => void }) {
  const [open, setOpen] = useState(true)
  const heading = useRef<HTMLButtonElement>(null)
  if (!fixes.length) return null
  const waiting = fixes.filter((f) => f.chosen === null && !isUndone(f))
  const undone = fixes.filter(isUndone)
  const done = fixes.filter((f) => f.chosen !== null)
  const act = 'min-h-9 font-semibold underline'
  // The button that was pressed goes away with its rule, so keyboard focus moves to the list's heading.
  const choose = (f: Fix, choice: number | null) => { heading.current?.focus({ preventScroll: true }); onFix(f, choice) }
  const item = (f: Fix, i: number) => (
    <li key={f.id} className="contents">
      <Collapse appear={false}>
        <motion.div className="border-t border-side-line py-1.5" initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.18, ease: 'easeOut', delay: Math.min(i, 4) * 0.065 }}>
          <p className="break-words">{isUndone(f) && <span className="text-soft">Undone. Was: </span>}{f.column && <strong>{f.column}: </strong>}{f.text}</p>
          <div className="flex flex-wrap gap-x-4">
            {f.options.map((o, n) => n !== f.chosen && <button key={o.label} disabled={busy} className={act} onClick={() => choose(f, n)}>{o.label}<span className="sr-only"> {f.column}</span></button>)}
            {f.chosen !== null && f.options.length > 0 && <button disabled={busy} className={act} onClick={() => choose(f, null)}>Undo<span className="sr-only"> {f.column ?? f.kind}</span></button>}
          </div>
        </motion.div>
      </Collapse>
    </li>
  )
  return (
    <div className="mt-1 text-sm">
      <button ref={heading} aria-expanded={open} className="flex min-h-9 w-full items-center justify-between gap-2 text-left font-semibold" onClick={() => setOpen(!open)}>
        <span>{done.length > 0 ? `${done.length} thing${done.length === 1 ? '' : 's'} tidied when opened` : 'Nothing tidied'}{waiting.length > 0 && <span className="text-bad">, {waiting.length} to check</span>}</span>
        <svg aria-hidden="true" viewBox="0 0 16 16" className={`size-4 shrink-0 transition-transform duration-200 ${open ? 'rotate-180' : ''}`} fill="none" stroke="currentColor" strokeWidth="2"><path d="m3 6 5 5 5-5" /></svg>
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <Collapse key="list">
            {waiting.length > 0 && <h4 className="pb-1 font-bold">Please check</h4>}
            <ul><AnimatePresence>{waiting.map(item)}</AnimatePresence></ul>
            {waiting.length > 0 && done.length > 0 && <h4 className="pt-2 pb-1 font-bold">Tidied</h4>}
            <ul><AnimatePresence>{done.map(item)}</AnimatePresence></ul>
            <ul><AnimatePresence>{undone.map(item)}</AnimatePresence></ul>
            <button className="btn-line mt-1 mb-2 min-h-9 w-full" onClick={() => { setOpen(false); heading.current?.focus({ preventScroll: true }) }}>Looks good</button>
          </Collapse>
        )}
      </AnimatePresence>
    </div>
  )
}
