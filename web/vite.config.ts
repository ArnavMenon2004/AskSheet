/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { createReadStream, statSync } from 'node:fs'
import type { IncomingMessage, ServerResponse } from 'node:http'
import { defineConfig, type Plugin } from 'vite'
import { MODEL_HOME } from './src/model.config'
import vercel from './vercel.json' with { type: 'json' }

// Use the live site's headers locally too, so problems show up before deploying.
const headers = Object.fromEntries(vercel.headers[0].headers.map((h) => [h.key, h.value]))
const { 'Content-Security-Policy': _csp, ...devHeaders } = headers // the dev server injects inline scripts

/** On your own computer, serve the models from upload/ so nothing has to be online yet. */
function localModels(): Plugin {
  const serve = (req: IncomingMessage, res: ServerResponse, next: () => void) => {
    const name = /^\/models\/([\w.-]+\.gguf)$/.exec(req.url ?? '')?.[1]
    const path = name && new URL(`../upload/${name}`, import.meta.url)
    const size = path && statSync(path, { throwIfNoEntry: false })?.size
    if (!path || !size) return next()
    const range = /bytes=(\d+)-(\d*)/.exec(req.headers.range ?? '')
    const start = Number(range?.[1] ?? 0)
    const end = range?.[2] ? Number(range[2]) : size - 1
    res.writeHead(range ? 206 : 200, { 'Content-Type': 'application/octet-stream', 'Content-Length': end - start + 1, 'Accept-Ranges': 'bytes', ETag: `"${size}"`, ...(range && { 'Content-Range': `bytes ${start}-${end}/${size}` }) })
    if (req.method === 'HEAD') return void res.end()
    const file = createReadStream(path, { start, end })
    res.on('close', () => file.destroy())
    file.pipe(res)
  }
  return {
    name: 'local-models',
    configureServer: (s) => void s.middlewares.use(serve),
    configurePreviewServer: (s) => void s.middlewares.use(serve),
    configResolved({ command }) {
      if (command === 'build' && !MODEL_HOME && !process.env.VITE_MODEL_HOME) throw new Error('Set MODEL_HOME in src/model.config.ts first, so visitors can download the models.')
    },
  }
}

export default defineConfig({
  plugins: [react(), tailwindcss(), localModels()],
  server: { headers: devHeaders },
  preview: { headers },
  optimizeDeps: { exclude: ['@duckdb/duckdb-wasm', '@wllama/wllama'] },
  build: { target: 'es2022', chunkSizeWarningLimit: 1200 },
  test: { environment: 'node', include: [process.env.T2S_GROUP ? 'src/**/*.bench.ts' : 'src/**/*.test.ts'] },
})
