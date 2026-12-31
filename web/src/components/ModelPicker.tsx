import { AnimatePresence, motion } from 'motion/react'
import { MODELS, type ModelKey } from '../model.config'
import { Collapse } from './effects'

export const size = (key: ModelKey) => (MODELS[key].megabytes < 1000 ? `${MODELS[key].megabytes} MB` : `${(MODELS[key].megabytes / 1000).toFixed(1)} GB`)

export type PickerStep = 'ask' | 'loading' | 'failed' | 'done'
type Props = {
  step: PickerStep
  done: number
  why: string
  chosen: ModelKey
  choices: ModelKey[]
  columns: number
  wide: boolean
  waiting: boolean
  onStart: (key: ModelKey) => void
  onClose: () => void
}

/** Choosing, downloading and retrying the AI model. The chosen one stays put while the others fold away. */
export default function ModelPicker({ step, done, why, chosen, choices, columns, wide, waiting, onStart, onClose }: Props) {
  const percent = step === 'done' ? 100 : Math.round(done * 100)
  const choosing = step === 'ask' || step === 'failed'
  const title = { ask: 'Your first question needs the AI model', loading: percent < 100 ? 'Downloading the AI model' : 'Starting the AI model', failed: "The AI model didn't load", done: 'The AI model is ready' }[step]
  const { megabytes } = MODELS[chosen]
  return (
    <section className="card">
      <h2 className="text-2xl font-extrabold tracking-tight" aria-live="polite">{title}</h2>
      {step === 'ask' && <p className="mt-2 max-w-prose">It's a one-time download, so Wi-Fi is best. Your browser keeps it for next time, and your data is never uploaded.</p>}
      {step === 'ask' && wide && <p className="mt-2 max-w-prose font-semibold">Your data has {columns} columns. Choose Fast for this one, because the others can take a minute or two to read it.</p>}
      {step === 'failed' && <p role="alert" className="mt-2 max-w-prose">{why} Check your connection and free disk space, then try again.</p>}
      <ul className="mt-5">
        <AnimatePresence initial={false}>
          {choices.filter((k) => choosing || k === chosen).map((k) => (
            <li key={k} className="contents">
              <Collapse>
                <div className="grid items-center gap-x-6 gap-y-3 border-t border-line py-5 sm:grid-cols-[1fr_auto]">
                  <div>
                    <h3 className="text-lg font-bold">{MODELS[k].label} <span className="font-normal text-soft">{size(k)}</span></h3>
                    <p className="text-soft">{MODELS[k].note}</p>
                    <div className="mt-2 flex items-center gap-3">
                      <span aria-hidden="true" className="h-2 w-28 shrink-0 overflow-hidden rounded-full bg-line"><span className="block h-full rounded-full bg-mark" style={{ width: `${MODELS[k].right}%` }} /></span>
                      <span className="text-sm">{MODELS[k].right} of 100 test questions right</span>
                    </div>
                  </div>
                  {choosing ? <button className={k === (step === 'failed' ? chosen : 'fast') ? 'btn-solid' : 'btn-line'} onClick={() => onStart(k)}>{step === 'failed' && k === chosen ? 'Try again' : 'Download and answer'}</button>
                    : step === 'done' && <Check />}
                  {!choosing && (
                    <div className="sm:col-span-2">
                      <div className="h-3 overflow-hidden rounded-full bg-line" role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} aria-label="Model download"><div className="h-full origin-left rounded-full bg-mark transition-transform duration-150" style={{ transform: `scaleX(${percent / 100})` }} /></div>
                      <p className="mt-2 text-soft">{Math.round((percent / 100) * megabytes).toLocaleString()} of {megabytes.toLocaleString()} MB. {waiting && step === 'loading' && "Your question will be answered when it's ready."}</p>
                    </div>
                  )}
                </div>
              </Collapse>
            </li>
          ))}
        </AnimatePresence>
      </ul>
      {choosing && <button className="min-h-11 font-semibold underline" onClick={onClose}>Not now</button>}
    </section>
  )
}

const Check = () => (
  <motion.svg aria-hidden="true" viewBox="0 0 24 24" className="size-9 text-mark" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ duration: 0.2, ease: 'easeOut' }}>
    <circle cx="12" cy="12" r="10" /><motion.path d="m7.5 12.5 3 3 6-6.5" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 0.25, delay: 0.08 }} />
  </motion.svg>
)
