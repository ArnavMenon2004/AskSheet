import { useState } from 'react'

/** The dashed box for opening files. Files can also be dropped anywhere on the page. */
export default function Dropzone({ label, busy, tall, dragging, onPick }: { label: string; busy: boolean; tall: boolean; dragging: boolean; onPick: () => void }) {
  const [over, setOver] = useState(false)
  const active = over && dragging
  return (
    <button type="button" className={`relative flex w-full flex-col items-center justify-center gap-1 rounded-lg p-5 text-center hover:bg-current/5 disabled:opacity-60 ${tall ? 'min-h-44' : 'min-h-28'}`} disabled={busy} onClick={onPick}
      onDragEnter={() => setOver(true)} onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false) }} onDrop={() => setOver(false)}>
      <svg aria-hidden="true" className="pointer-events-none absolute inset-0 size-full overflow-visible"><rect x="1" y="1" rx="8" className={active ? 'march' : ''} style={{ width: 'calc(100% - 2px)', height: 'calc(100% - 2px)' }} fill={dragging ? 'currentColor' : 'none'} fillOpacity={active ? 0.14 : 0.06} stroke="currentColor" strokeWidth="2" strokeDasharray="8 6" /></svg>
      {tall && <svg aria-hidden="true" viewBox="0 0 48 40" className={`mb-3 w-16 transition-transform duration-200 ${active ? 'scale-[1.06]' : ''}`} fill="none" stroke="currentColor" strokeWidth="2.5"><rect x="2" y="2" width="44" height="36" rx="4" /><path d="M2 13h44M2 25.5h44M17 2v36M32 13v25" /></svg>}
      <span className={`text-xl font-extrabold transition-transform duration-200 ${active && !tall ? 'scale-[1.06]' : ''}`}>{busy ? 'Opening…' : dragging ? 'Drop to open' : label}</span>
      <span>Drop it here, or click to choose</span>
      <span className="text-sm">CSV, Excel, SQLite or DuckDB</span>
    </button>
  )
}
