import { motion } from 'motion/react'
import { BorderBeam } from './effects'

export type Stage = 'reading' | 'writing' | 'running'
const LABELS: Record<Stage, string> = { reading: 'Reading columns', writing: 'Writing SQL', running: 'Running locally' }

/** What the AI is doing with a question. The SQL appears here as it's written, then moves into the answer. */
export default function Working({ question, stage, stages, draft, hint, onStop }: { question: string; stage: Stage; stages: Stage[]; draft: string; hint: string; onStop: () => void }) {
  const now = stages.indexOf(stage)
  return (
    <section className="card relative">
      <BorderBeam />
      <div className="flex items-start justify-between gap-4">
        <h2 className="text-balance text-2xl font-extrabold leading-tight tracking-tight sm:text-3xl">{question}</h2>
        <button className="btn-line shrink-0" onClick={onStop}>Stop</button>
      </div>
      <ol className="mt-5 flex flex-wrap gap-x-7 gap-y-2">
        {stages.map((s, i) => (
          <li key={s} aria-current={i === now ? 'step' : undefined} className={`flex items-center gap-2 ${i === now ? 'font-semibold' : 'text-soft'}`}>
            <span aria-hidden="true" className={`grid size-5 place-items-center rounded-full border-2 ${i <= now ? 'border-mark' : 'border-line'} ${i < now ? 'bg-mark text-card' : ''}`}>
              {i < now ? <svg viewBox="0 0 12 12" className="size-3" fill="none" stroke="currentColor" strokeWidth="2.5"><path d="M2 6.5 5 9l5-6" /></svg> : i === now && <span className="pulse size-2 rounded-full bg-mark" />}
            </span>
            {LABELS[s]}
          </li>
        ))}
      </ol>
      <p role="status" className="sr-only">{`${LABELS[stage]} for “${question}”`}</p>
      {draft ? <motion.pre layoutId="sql" layout="position" transition={{ duration: 0.25, ease: 'easeOut' }} className="mt-5 whitespace-pre-wrap break-words rounded-md border border-line bg-field p-3 font-mono text-base">{draft}</motion.pre>
        : <p className="mt-5 max-w-prose text-soft">{hint}</p>}
    </section>
  )
}
