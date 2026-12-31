export type Theme = 'light' | 'dark'

const saved = (): Theme | null => {
  try { const t = localStorage.getItem('theme'); return t === 'light' || t === 'dark' ? t : null } catch { return null }
}

/** The visitor's choice, or their device's setting until they choose. */
export const currentTheme = (): Theme => saved() ?? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')

export function applySavedTheme() {
  const theme = saved()
  if (theme) document.documentElement.dataset.theme = theme
}

export function setTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme
  try { localStorage.setItem('theme', theme) } catch { /* private windows may refuse; the choice still works until the page closes */ }
}
