import { Wllama } from '@wllama/wllama'
import wasm from '@wllama/wllama/esm/wasm/wllama.wasm?url'
import compatWasm from '@wllama/wllama-compat/wasm/wllama.wasm?url'
import { MODEL_HOME, MODELS, type ModelKey } from '../model.config'
import { extractSql, messages, type Message } from './prompt'

const CONTEXT = 4096
const REPLY = 300
const ANSWER_MINUTES = 5 // generous, because a slow laptop with a wide file can need a few minutes

type Ask = Parameters<Wllama['createChatCompletion']>[0] & { stream?: false }
/** The same settings the models were tested with. Qwen3.5 would otherwise "think" before answering. */
const settings = { temperature: 0, cache_prompt: true, chat_template_kwargs: { enable_thinking: false } }

let engine: Wllama | null = null
let winding: Promise<unknown> = Promise.resolve() // a stopped answer that the engine is still finishing
let read: string | null = null // the table description the engine has read, or is reading
let reading: AbortController | null = null
let loading: { key: ModelKey; done: Promise<void> } | null = null

/** Where to download a model from. On your own computer it comes from upload/ (see vite.config.ts). */
export function modelUrl(key: ModelKey): string {
  const home = import.meta.env.VITE_MODEL_HOME || (import.meta.env.DEV ? '/models' : MODEL_HOME)
  return new URL(`${home}/${MODELS[key].file}`, location.origin).href
}

/** A damaged file can have the right size and still load, but then it writes nonsense. Ask it something easy. */
async function works(w: Wllama): Promise<boolean> {
  const r = await w.createChatCompletion({ messages: messages('CREATE TABLE sales(city VARCHAR, amount BIGINT);', 'What is the total amount?'), max_tokens: 40, ...settings } as Ask)
  return /^select\b.*\bamount\b.*\bfrom\s+sales\b/is.test(extractSql((r as unknown as { choices: { message: { content: string | null } }[] }).choices[0].message.content ?? ''))
}

/** Download (first visit) or open (later visits) the model. Retries, because big downloads can drop. */
export function loadModel(key: ModelKey, onProgress: (fraction: number) => void): Promise<void> {
  if (loading?.key === key) return loading.done
  void navigator.storage?.persist?.().catch(() => {}) // ask the browser not to clear the model when space runs low
  const url = modelUrl(key)
  const done = (async () => {
    reading?.abort()
    await engine?.exit().catch(() => {}) // two models at once could run out of memory
    engine = null
    read = null
    let last: unknown
    for (let attempt = 0; attempt < 3; attempt++) {
      const w = new Wllama({ default: wasm }, { suppressNativeLog: true })
      w.setCompat({ wasm: compatWasm }) // Safari needs this build. The two packages must be the same version.
      try {
        await w.loadModelFromUrl(url, {
          n_ctx: CONTEXT,
          n_batch: 128, // Stop only works between steps. 128 was as fast as 512 in our tests, and 32 was slower.
          n_gpu_layers: 0, // the processor beat integrated graphics in our tests
          n_threads: Math.max(1, Math.min(6, Math.floor((navigator.hardwareConcurrency || 2) / 2))),
          progressCallback: ({ loaded, total }) => onProgress(total ? loaded / total : 0),
        })
        if (!(await works(w))) {
          await w.cacheManager.delete(url)
          throw new Error('The downloaded model was damaged.')
        }
        engine = w
        winding = Promise.resolve()
        return
      } catch (e) {
        last = e
        await w.exit().catch(() => {})
        await new Promise((r) => setTimeout(r, 1000 * (attempt + 1)))
      }
    }
    throw last
  })()
  loading = { key, done }
  done.catch(() => { loading = null })
  return done
}

// Roughly 3 characters per token; leave room for the reply.
const tooLong = (text: string) => text.length / 3 > CONTEXT - REPLY - 100

/** Read the table description before the first question. It is most of the wait, and the engine remembers it. */
export function readAhead(schema: string): void {
  if (!engine || !schema || schema === read || tooLong(schema)) return
  reading?.abort()
  const mine = (reading = new AbortController())
  read = schema
  const before = winding
  winding = (async () => {
    await before
    if (mine.signal.aborted || !engine) return
    await engine.createChatCompletion({ messages: messages(schema, 'How many rows are there?'), max_tokens: 1, abortSignal: AbortSignal.any([mine.signal, AbortSignal.timeout(ANSWER_MINUTES * 60_000)]), ...settings } as Ask)
  })().catch(() => { if (reading === mine) read = null })
}

type Options = { failed?: { sql: string; error: string }; signal?: AbortSignal; onText?: (sql: string) => void }

export async function writeSql(schema: string, question: string, { failed, signal, onText }: Options = {}): Promise<string> {
  if (!engine) throw new Error('The model is not loaded yet.')
  if (tooLong(schema + question)) {
    throw new Error('Your tables have too many columns for this small model. Remove the tables you don\'t need and try again.')
  }
  const chat: Message[] = messages(schema, question)
  if (failed) {
    chat.push({ role: 'assistant', content: failed.sql })
    chat.push({ role: 'user', content: `That query failed: ${failed.error}\nWrite a corrected query.` })
  }
  if (read !== schema) reading?.abort() // it is reading something else
  read = schema
  const limit = AbortSignal.timeout(ANSWER_MINUTES * 60_000)
  const stop = signal ? AbortSignal.any([signal, limit]) : limit
  const before = winding
  let reply = ''
  const work = (async () => {
    await before
    stop.throwIfAborted()
    await engine!.createChatCompletion({
      messages: chat, max_tokens: REPLY, abortSignal: stop, ...settings, stream: true,
      onData: (chunk) => {
        reply += chunk.choices[0]?.delta.content ?? ''
        if (!stop.aborted) onText?.(extractSql(reply))
      },
    })
  })()
  winding = work.catch(() => {})
  try {
    // The engine can take several seconds to notice a stop, so don't make the visitor wait for it.
    await Promise.race([work, new Promise<never>((_, no) => stop.addEventListener('abort', () => no(stop.reason), { once: true }))])
  } catch (e) {
    if (limit.aborted && !signal?.aborted) throw new Error(`The AI took longer than ${ANSWER_MINUTES} minutes, so it was stopped. Try the Fast model or a file with fewer columns.`)
    throw e
  }
  const sql = extractSql(reply)
  if (!sql) throw new Error('The model gave an empty reply. Try wording the question differently.')
  return sql
}
