import { AnimatePresence } from 'motion/react'
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import Answer, { type Entry } from './components/Answer'
import DataPanel from './components/DataPanel'
import Dropzone from './components/Dropzone'
import { Collapse, DotPattern, Rise } from './components/effects'
import ModelPicker, { size, type PickerStep } from './components/ModelPicker'
import ThemeToggle from './components/ThemeToggle'
import Working, { type Stage } from './components/Working'
import { addCsvText, addFile, changeType, clearTables, dropTable, firstLine, listTables, schemaText, select, setFix, type Table } from './lib/db'
import { loadModel, readAhead, writeSql } from './lib/model'
import { cleanSchema } from './lib/prompt'
import { isUndone } from './lib/format'
import { EXAMPLES, sampleTables } from './lib/sample'
import { startersFor } from './lib/starters'
import { MODELS, type ModelKey } from './model.config'

type ModelState = { step: 'off' } | { step: 'ask' } | { step: 'loading'; done: number } | { step: 'ready' } | { step: 'failed'; why: string }

const KEYS = Object.keys(MODELS) as ModelKey[]
const WIDE = 50 // columns. Reading this many takes the larger models a minute or more.
const phone = /Mobi|Android|iPhone|iPad/i.test(navigator.userAgent) || (navigator.maxTouchPoints > 1 && /Mac/.test(navigator.userAgent)) // iPads say they are Macs

const narrowScreen = matchMedia('(max-width: 1023px)')
const useNarrow = () => useSyncExternalStore((f) => { narrowScreen.addEventListener('change', f); return () => narrowScreen.removeEventListener('change', f) }, () => narrowScreen.matches)

let nextId = 1
const attempt = async (sql: string) => {
  try { return { result: await select(sql), error: null } } catch (e) { return { result: null, error: firstLine(e) } }
}

export default function App() {
  const [tables, setTables] = useState<Table[]>([])
  const [sample, setSample] = useState(true)
  const [schema, setSchema] = useState<string | null>(null)
  const [dataError, setDataError] = useState<string | null>(null)
  const [opening, setOpening] = useState(true)
  const [question, setQuestion] = useState('')
  const [entries, setEntries] = useState<Entry[]>([])
  const [current, setCurrent] = useState<number | null>(null)
  const [thinking, setThinking] = useState<string | null>(null)
  const [draft, setDraft] = useState('')
  const [stage, setStage] = useState<Stage>('reading')
  const [justLoaded, setJustLoaded] = useState(false)
  const [chips, setChips] = useState<string[]>([])
  const [hold, setHold] = useState(0)
  const [drawer, setDrawer] = useState(false)
  const [askError, setAskError] = useState<string | null>(null)
  const [model, setModel] = useState<ModelState>({ step: 'off' })
  const [chosen, setChosen] = useState<ModelKey>('fast')
  const [dragging, setDragging] = useState(false)
  const started = useRef(false)
  const changing = useRef<Promise<void>>(Promise.resolve())
  const abort = useRef<AbortController | null>(null)
  const results = useRef<HTMLElement>(null)
  const slot = useRef<HTMLDivElement>(null)
  const narrow = useNarrow()

  const add = useCallback((e: Omit<Entry, 'id'>) => {
    const entry = { ...e, id: nextId++ }
    setEntries((old) => [entry, ...old.filter((o) => o.question !== e.question)].slice(0, 20))
    setCurrent(entry.id)
  }, [])

  const example = useCallback(async (i: number) => add({ ...EXAMPLES[i], ...(await attempt(EXAMPLES[i].sql)), by: 'example' }), [add])

  /** Run a change to the data, then refresh what the page knows about it. */
  const change = useCallback(async (work: () => Promise<void>) => {
    // One at a time, or a file dropped while the sample is opening would be lost.
    const before = changing.current
    let finished = () => {}
    changing.current = new Promise<void>((done) => { finished = done })
    await before
    setOpening(true)
    setDataError(null)
    try { await work() } catch (e) { setDataError(firstLine(e)) }
    try { setTables(await listTables()) } catch (e) { setDataError(`The database couldn't start in this browser. ${firstLine(e)}`) }
    setOpening(false)
    finished()
  }, [])

  const reset = () => { abort.current?.abort(); setEntries([]); setCurrent(null); setAskError(null) }

  const openSample = useCallback(async () => {
    reset()
    setQuestion('')
    await change(async () => {
      await clearTables()
      for (const [name, csv] of Object.entries(sampleTables())) await addCsvText(csv, name)
      setSample(true)
      setSchema(null)
      await example(0)
    })
  }, [change, example])

  useEffect(() => {
    if (started.current) return
    started.current = true
    void openSample()
  }, [openSample])

  const openFiles = useCallback(async (files: File[]) => {
    if (!files.length) return
    await change(async () => {
      if (sample || schema) { await clearTables(); reset(); setSample(false); setSchema(null) }
      setQuestion('')
      const failed: string[] = []
      for (const f of files) {
        try { await addFile(f) } catch (e) { failed.push(`${f.name}: ${firstLine(e)}`) }
      }
      if (failed.length) throw new Error(failed.join(' '))
    })
  }, [change, sample, schema])

  useEffect(() => {
    const over = (e: DragEvent) => { if (e.dataTransfer?.types.includes('Files')) { e.preventDefault(); setDragging(true) } }
    const leave = (e: DragEvent) => { if (!e.relatedTarget) setDragging(false) }
    const drop = (e: DragEvent) => { e.preventDefault(); setDragging(false); void openFiles([...(e.dataTransfer?.files ?? [])]) }
    window.addEventListener('dragover', over); window.addEventListener('dragleave', leave); window.addEventListener('drop', drop)
    return () => { window.removeEventListener('dragover', over); window.removeEventListener('dragleave', leave); window.removeEventListener('drop', drop) }
  }, [openFiles])

  // Read a newly opened file straight away, so the first answer comes sooner.
  useEffect(() => {
    if (model.step !== 'ready' || opening) return
    let current = true
    void (schema ? Promise.resolve(schema) : schemaText()).then((s) => { if (current) readAhead(s) }).catch(() => {})
    return () => { current = false }
  }, [model.step, opening, schema, tables])

  /** Bring the results into view when they start low on the screen, or above it. */
  const showResults = () => requestAnimationFrame(() => {
    const top = results.current?.getBoundingClientRect().top ?? 0
    if (top < 0 || top > innerHeight * 0.6) results.current?.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
  })

  // Suggest questions about the visitor's own columns.
  useEffect(() => {
    if (sample || schema || !tables.length) return setChips([])
    if (opening) return // keep the current ones, so the header doesn't jump
    let current = true
    const main = tables.reduce((a, b) => (b.rowCount > a.rowCount ? b : a))
    void startersFor(main).then((c) => { if (current) setChips(tables.length > 1 ? c.filter((q) => !q.startsWith('How many rows')) : c) }).catch(() => {})
    return () => { current = false }
  }, [sample, schema, opening, tables])

  /** Keep the space the last answer took, so the page doesn't jump while the next one is worked out. */
  const holdHeight = () => setHold((h) => h || (slot.current?.offsetHeight ?? 0))

  const answer = async (q: string) => {
    holdHeight()
    setAskError(null)
    setDraft('')
    setStage('reading')
    setThinking(q)
    abort.current = new AbortController()
    const { signal } = abort.current
    const onText = (text: string) => { setDraft(text); setStage('writing') }
    try {
      const context = schema ?? (await schemaText())
      if (!context) throw new Error('Open a file first, so there is something to ask about.')
      let sql = await writeSql(context, q, { signal, onText })
      if (schema) return add({ question: q, sql, result: null, error: null, by: 'model' })
      setDraft(sql)
      setStage('running')
      let run = await attempt(sql)
      let note: string | undefined
      if (run.error) {
        setDraft('')
        setStage('writing')
        const second = await writeSql(context, q, { failed: { sql, error: run.error }, signal, onText })
        setDraft(second)
        setStage('running')
        const again = await attempt(second)
        if (!again.error) { sql = second; run = again; note = 'Its first try failed, so it wrote a corrected version.' }
      }
      add({ question: q, sql, ...run, by: 'model', note })
      showResults()
    } catch (e) {
      if (!signal.aborted) setAskError(firstLine(e))
    } finally {
      setThinking(null)
      setHold(0)
    }
  }

  const start = async (key: ModelKey, q: string) => {
    holdHeight()
    setChosen(key)
    setAskError(null)
    setModel({ step: 'loading', done: 0 })
    try {
      await loadModel(key, (done) => setModel((m) => (m.step === 'loading' ? { step: 'loading', done } : m)))
      setModel({ step: 'ready' })
      setJustLoaded(true) // a short tick, then the card folds away
      setTimeout(() => setJustLoaded(false), 900)
    } catch (e) {
      return setModel({ step: 'failed', why: firstLine(e) })
    }
    if (q) await answer(q)
    else setHold(0)
  }

  const ask = (q: string) => {
    if (!q.trim() || thinking) return
    showResults()
    const ready = sample && !schema ? EXAMPLES.findIndex((e) => e.question === q.trim()) : -1
    if (ready >= 0) return void example(ready)
    if (model.step === 'ready') return void answer(q.trim())
    if (model.step !== 'loading') { holdHeight(); setModel({ step: 'ask' }) }
  }

  const shown = entries.find((e) => e.id === current)
  const choices = KEYS.filter((k) => k !== 'best' || !phone) // it needs more memory than a phone allows
  const columns = schema ? schema.split(',').length : tables.reduce((n, t) => n + t.columns.length, 0)
  const wide = columns > WIDE
  const trying = sample && !schema
  const pickFiles = () => document.getElementById('files')?.click()
  const picker: PickerStep | null = model.step === 'ready' ? (justLoaded ? 'done' : null) : model.step === 'off' ? null : model.step
  const tryExample = (i: number) => { setQuestion(EXAMPLES[i].question); setAskError(null); setHold(0); if (model.step === 'ask' || model.step === 'failed') setModel({ step: 'off' }); void example(i); showResults() }
  const suggestions = trying ? EXAMPLES.map((e, i) => ({ q: e.question, go: () => tryExample(i) })) : chips.map((q) => ({ q, go: () => { setQuestion(q); ask(q) } }))
  const rows = tables.reduce((n, t) => n + t.rowCount, 0)
  const toCheck = tables.flatMap((t) => t.fixes).filter((f) => f.chosen === null && !isUndone(f)).length
  const openLabel = trying || schema ? 'Open your own file' : 'Add another file'
  const panel = (
    <DataPanel tables={schema ? [] : tables} sample={trying} schema={schema} busy={opening} error={narrow ? null : dataError} onSample={() => void openSample()}
      onSchema={(t) => { try { setSchema(cleanSchema(t)); reset(); setQuestion(''); setDataError(null) } catch (e) { setDataError(firstLine(e)) } }}
      onRemove={(t) => void change(() => dropTable(t))} onType={(t, c, ty) => void change(() => changeType(t, c, ty))} onFix={(t, id, choice) => void change(() => setFix(t, id, choice))} />
  )

  return (
    <div className="min-h-dvh">
      <input id="files" type="file" multiple hidden accept=".csv,.tsv,.txt,.xlsx,.xls,.db,.sqlite,.sqlite3,.duckdb" onChange={(e) => { void openFiles([...(e.target.files ?? [])]); e.target.value = '' }} />
      <header className="relative overflow-hidden bg-top text-on-top">
        <DotPattern />
        <div className={`relative mx-auto grid max-w-7xl gap-x-12 gap-y-5 px-5 lg:grid-cols-[minmax(0,1fr)_320px] lg:gap-y-7 lg:px-10 ${trying ? 'py-6 lg:pt-7 lg:pb-12' : 'py-6'}`}>
          <div className="flex items-center justify-between lg:col-span-2">
            <p className="text-xl font-extrabold">AskSheet</p>
            <ThemeToggle />
          </div>
          {narrow && (
            <div>
              <div className="flex gap-3">
                <button className="flex min-h-12 flex-1 items-center justify-between gap-3 rounded-md bg-side px-4 text-left text-ink" aria-expanded={drawer} aria-controls="data" onClick={() => setDrawer(!drawer)}>
                  <span className="truncate"><strong className="font-semibold">{schema ? 'Table structure' : trying ? 'Sample data' : tables.length === 1 ? tables[0].name : 'Your data'}</strong>{!schema && <span className="text-sm text-soft"> {toCheck ? `${toCheck} to check` : `${rows.toLocaleString()} rows`}</span>}</span>
                  <svg aria-hidden="true" viewBox="0 0 16 16" className={`size-4 shrink-0 transition-transform duration-200 ${drawer ? 'rotate-180' : ''}`} fill="none" stroke="currentColor" strokeWidth="2"><path d="m3 6 5 5 5-5" /></svg>
                </button>
                <button className="btn min-h-12 shrink-0 border-2 border-dashed border-current" disabled={opening} aria-label={openLabel} onClick={pickFiles}>{opening ? 'Opening…' : trying || schema ? 'Open file' : 'Add file'}</button>
              </div>
              <div id="data"><AnimatePresence initial={false}>{drawer && <Collapse><div className="pt-3">{panel}</div></Collapse>}</AnimatePresence></div>
              {dataError && <p role="alert" className="mt-3 rounded-md bg-side p-4 font-semibold text-bad">{dataError}</p>}
            </div>
          )}
          <div>
            <h1 className={`text-balance font-extrabold leading-[1.05] tracking-tight ${trying ? 'text-4xl sm:text-5xl lg:text-6xl' : 'text-3xl'}`}>Ask your spreadsheet a question</h1>
            {trying && <p className="mt-4 max-w-prose text-lg">Type it in plain English and get the answer, a chart and the SQL behind it. Your data never leaves this device.</p>}
            <form className="mt-6 flex flex-col gap-3 sm:flex-row" onSubmit={(e) => { e.preventDefault(); ask(question) }}>
              <label htmlFor="question" className="sr-only">Your question</label>
              <input id="question" value={question} onChange={(e) => setQuestion(e.target.value)} autoComplete="off" placeholder={trying ? 'Ask about the sample data' : 'Ask about your data'}
                className="block min-h-16 flex-1 rounded-lg bg-field px-5 text-lg text-ink placeholder:text-soft" />
              <button className="btn min-h-16 bg-[#04140d] px-9 text-lg text-white hover:opacity-90" disabled={!question.trim() || !!thinking || model.step === 'loading'}>Ask</button>
            </form>
            {suggestions.length > 0 && (
              <div className="mt-4">
                <p>{trying ? 'Try one on the sample shop:' : 'Try one on your data:'}</p>
                <div className="mt-2 flex flex-wrap gap-2">
                  {suggestions.map(({ q, go }) => <button key={q} disabled={opening || !!thinking || model.step === 'loading'} className="min-h-11 rounded-md border border-current px-3 py-1.5 text-left font-semibold hover:bg-current/10 disabled:opacity-60" onClick={go}>{q}</button>)}
                </div>
              </div>
            )}
          </div>
          {!narrow && <Dropzone label={openLabel} busy={opening} tall={trying} dragging={dragging} onPick={pickFiles} />}
        </div>
      </header>

      <div className="mx-auto grid max-w-7xl gap-6 px-5 py-6 lg:grid-cols-[minmax(0,1fr)_320px] lg:gap-x-12 lg:px-10 lg:py-10">
      <main ref={results} className="scroll-mt-4 space-y-6" aria-busy={opening || !!thinking}>
        <div ref={slot} style={{ minHeight: hold || undefined }}>
          <AnimatePresence initial={false}>
            {picker && (
              <Collapse key="picker">
                <div className="pb-6"><ModelPicker step={picker} done={model.step === 'loading' ? model.done : 0} why={model.step === 'failed' ? model.why : ''} chosen={chosen} choices={choices} columns={columns} wide={wide} waiting={!!question.trim()} onStart={(k) => void start(k, question.trim())} onClose={() => { setModel({ step: 'off' }); setHold(0) }} /></div>
              </Collapse>
            )}
          </AnimatePresence>
          {thinking ? (
            <Working question={thinking} stage={stage} stages={schema ? ['reading', 'writing'] : ['reading', 'writing', 'running']} draft={draft} onStop={() => abort.current?.abort()}
              hint={wide && chosen !== 'fast' ? `Your data has ${columns} columns, so this can take a minute or two. Fast is much quicker for wide data.` : 'The first question about a file takes the longest.'} />
          ) : picker && picker !== 'done' ? null : (
            <>
              {askError && <p role="alert" className="card mb-6 text-bad">{askError}</p>}
              {shown ? <Rise key={shown.id}><Answer entry={shown} tables={schema ? [] : tables} onRun={schema ? null : async (sql) => add({ question: shown.question, sql, ...(await attempt(sql)), by: 'you' })} /></Rise>
                : !opening && <p className="card text-lg">{schema ? 'Ask a question above to get SQL for these tables.' : tables.length ? 'Your data is ready. Pick a question above, or type your own.' : 'Open a file to get started.'}</p>}
            </>
          )}
        </div>

        {entries.length > 1 && (
          <nav className="card" aria-label="Earlier questions">
            <h2 className="text-lg font-bold">Earlier questions</h2>
            <ul>{entries.filter((e) => e.id !== current).map((e) => <li key={e.id}><button className="min-h-11 text-left underline" onClick={() => setCurrent(e.id)}>{e.question}</button></li>)}</ul>
          </nav>
        )}
        <footer className="pt-2 text-sm text-soft">
          <p>{model.step === 'ready' ? `${MODELS[chosen].label} model in use. ` : ''}Based on {chosen === 'best' ? 'Qwen3.5' : 'Qwen2.5-Coder'}, trained further for this site. Answers can be wrong, so check anything important.</p>
          {model.step === 'ready' && (
            <div className="flex flex-wrap gap-x-5">
              {choices.filter((k) => k !== chosen).map((k) => <button key={k} className="min-h-11 font-semibold underline" disabled={!!thinking} onClick={() => void start(k, shown?.by === 'model' ? shown.question : '')}>Switch to {MODELS[k].label} ({size(k)})</button>)}
            </div>
          )}
        </footer>
      </main>

      {!narrow && panel}
      </div>

      {dragging && <p className="pointer-events-none fixed inset-x-0 bottom-8 z-10 mx-auto w-fit rounded-md bg-ink px-6 py-3 text-lg font-bold text-bg">Drop anywhere to open</p>}
    </div>
  )
}
