import { motion } from 'motion/react'
import { useMemo, useState } from 'react'
import { columnTitle, isNumeric } from '../lib/chart'
import type { Result } from '../lib/db'
import type { Format } from '../lib/format'

export default function ResultTable({ result, rows, formats }: { result: Result; rows: Result['rows']; formats: Format[] }) {
  const [shown, setShown] = useState(50)
  const ids = useMemo(() => new Map(result.rows.map((r, i) => [r, i])), [result])
  const slides = rows.length <= 50 // moving hundreds of rows at once would stutter
  return (
    <>
      <div className="max-h-[480px] overflow-auto border-y border-line" tabIndex={0} role="region" aria-label="Result table">
        <table className="w-full border-collapse text-[15px]">
          <thead>
            <tr>{result.columns.map((c, i) => <th key={i} scope="col" className={`sticky top-0 z-1 whitespace-nowrap bg-card px-3 py-2 font-semibold first:pl-0 ${isNumeric(c.type) ? 'text-right' : 'text-left'}`}>{columnTitle(c.name)}</th>)}</tr>
          </thead>
          <tbody>
            {rows.slice(0, shown).map((r) => (
              <motion.tr key={ids.get(r)} layout={slides && 'position'} transition={{ duration: 0.25, ease: 'easeOut' }} className="border-t border-line">
                {r.map((v, j) => <td key={j} className={`max-w-80 truncate px-3 py-2 first:pl-0 ${isNumeric(result.columns[j].type) ? 'text-right' : ''}`} title={v ?? undefined}>{formats[j](v)}</td>)}
              </motion.tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-sm text-soft">
        {result.truncated ? 'Showing the first 5,000 rows of a longer result.' : `${result.rows.length.toLocaleString()} row${result.rows.length === 1 ? '' : 's'}`}
        {shown < rows.length && <button className="ml-3 min-h-11 font-semibold text-ink underline" onClick={() => setShown(shown + 200)}>Show more</button>}
      </p>
    </>
  )
}
