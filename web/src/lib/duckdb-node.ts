// Lets tests and the spreadsheet benchmark run the website's real import code outside a browser.
import { createRequire } from 'node:module'

export async function nodeDuckDb() {
  const need = createRequire(import.meta.url)
  const entry = need.resolve('@duckdb/duckdb-wasm/dist/duckdb-node-blocking.cjs')
  const duck = need(entry)
  const dist = entry.replace(/[^\\/]+$/, '')
  const db = await duck.createDuckDB({ mvp: { mainModule: `${dist}duckdb-mvp.wasm`, mainWorker: '' }, eh: { mainModule: `${dist}duckdb-eh.wasm`, mainWorker: '' } }, new duck.VoidLogger(), duck.NODE_RUNTIME)
  await db.instantiate()
  class AsyncDuckDB {
    async instantiate() {}
    async connect() { const c = db.connect(); return { query: async (q: string) => c.query(q), send: async (q: string) => c.send(q), cancelSent: async () => false } }
    async registerFileBuffer(name: string, data: Uint8Array) {
      db.registerFileBuffer(name, structuredClone(data, { transfer: [data.buffer as ArrayBuffer] })) // the browser version takes the memory too
    }
    async dropFile(name: string) { db.dropFile(name) }
  }
  return { AsyncDuckDB, VoidLogger: class {}, selectBundle: async () => ({ mainWorker: 'x', mainModule: 'x' }) }
}
