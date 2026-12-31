import { motion } from 'motion/react'
import type { Format } from '../lib/format'
import type { Result } from '../lib/db'

/** Horizontal bars. Each row keeps its key, so changing the order slides the rows to their new places. */
export default function BarRows({ rows, label, value, labels, values }: { rows: Result['rows']; label: number; value: number; labels: Format; values: Format }) {
  const numbers = rows.map((r) => (r[value] === null ? 0 : Number(r[value])))
  const low = Math.min(0, ...numbers)
  const span = Math.max(0, ...numbers) - low || 1
  const at = (n: number) => ((n - low) / span) * 100
  return (
    <ul className="grid grid-cols-[minmax(0,max-content)_minmax(0,1fr)] gap-x-3">
      {rows.map((r, i) => {
        const n = numbers[i]
        const name = labels(r[label])
        return (
          <motion.li key={r[label] ?? '–'} layout="position" transition={{ duration: 0.25, ease: 'easeOut' }} title={`${name}: ${values(r[value])}`} className="col-span-2 grid min-h-9 grid-cols-subgrid items-center rounded hover:bg-line/50">
            <span className="max-w-28 truncate text-right text-sm sm:max-w-48">{name}</span>
            <span className="relative mr-28 h-6">
              <motion.span aria-hidden="true" className={`absolute inset-y-0 bg-mark ${n < 0 ? 'rounded-l' : 'rounded-r'}`} style={{ left: `${at(Math.min(0, n))}%`, width: `${(Math.abs(n) / span) * 100}%`, transformOrigin: n < 0 ? 'right' : 'left' }}
                initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ duration: 0.28, ease: 'easeOut', delay: i * 0.025 }} />
              <span className="absolute inset-y-0 flex items-center whitespace-nowrap pl-2 text-sm" style={{ left: `${at(Math.max(0, n))}%` }}>{values(r[value])}</span>
            </span>
          </motion.li>
        )
      })}
    </ul>
  )
}
