import { useCallback, useEffect, useSyncExternalStore } from 'react'

/** Colour theme: the user's choice, or follow the OS ("system"). Applied as
 * the `dark` class on <html>; index.html applies it before first paint. */
export type ThemeChoice = 'light' | 'dark' | 'system'
export const THEME_KEY = 'chronolegal-theme'

const listeners = new Set<() => void>()
const media = () => (typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null)

export function readThemeChoice(): ThemeChoice {
  try {
    const v = localStorage.getItem(THEME_KEY)
    return v === 'light' || v === 'dark' ? v : 'system'
  } catch {
    return 'system'
  }
}

export function resolveTheme(choice: ThemeChoice): 'light' | 'dark' {
  if (choice !== 'system') return choice
  return media()?.matches ? 'dark' : 'light'
}

export function applyTheme(choice: ThemeChoice = readThemeChoice()) {
  const resolved = resolveTheme(choice)
  const root = document.documentElement
  root.classList.toggle('dark', resolved === 'dark')
  root.style.colorScheme = resolved
}

export function setThemeChoice(choice: ThemeChoice) {
  try {
    if (choice === 'system') localStorage.removeItem(THEME_KEY)
    else localStorage.setItem(THEME_KEY, choice)
  } catch {
    /* storage unavailable: still apply for this session */
  }
  applyTheme(choice)
  listeners.forEach((l) => l())
}

function subscribe(cb: () => void) {
  listeners.add(cb)
  const m = media()
  const onOs = () => {
    if (readThemeChoice() === 'system') applyTheme('system')
    cb()
  }
  m?.addEventListener?.('change', onOs)
  return () => {
    listeners.delete(cb)
    m?.removeEventListener?.('change', onOs)
  }
}

export function useTheme() {
  const choice = useSyncExternalStore(subscribe, readThemeChoice, () => 'system' as ThemeChoice)
  const resolved = resolveTheme(choice)
  useEffect(() => applyTheme(choice), [choice])
  const toggle = useCallback(() => setThemeChoice(resolved === 'dark' ? 'light' : 'dark'), [resolved])
  return { choice, resolved, setTheme: setThemeChoice, toggle }
}
