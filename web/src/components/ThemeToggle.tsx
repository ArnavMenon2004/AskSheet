import { useEffect, useState } from 'react'
import { currentTheme, setTheme, type Theme } from '../lib/theme'

export default function ThemeToggle() {
  const [theme, show] = useState<Theme>(currentTheme)
  useEffect(() => {
    const system = matchMedia('(prefers-color-scheme: dark)')
    const update = () => show(currentTheme())
    system.addEventListener('change', update)
    return () => system.removeEventListener('change', update)
  }, [])
  const next = theme === 'dark' ? 'light' : 'dark'
  return (
    <button type="button" aria-label={`Switch to ${next} mode`} title={`Switch to ${next} mode`} className="grid size-11 shrink-0 place-items-center rounded-md border border-current hover:bg-current/10" onClick={() => { setTheme(next); show(next) }}>
      <svg aria-hidden="true" viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        {theme === 'dark' ? <><circle cx="12" cy="12" r="4.5" /><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></> : <path d="M20.5 14.5A8.5 8.5 0 0 1 9.5 3.5a8.5 8.5 0 1 0 11 11z" />}
      </svg>
    </button>
  )
}
