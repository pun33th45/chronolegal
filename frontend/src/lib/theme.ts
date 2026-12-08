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

let transitionTimer: ReturnType<typeof setTimeout> | undefined

export function setThemeChoice(choice: ThemeChoice) {
  // Colours ease over 200ms on a user switch (globals.css .theme-transition;
  // zeroed under prefers-reduced-motion). Never on first paint.
  const root = document.documentElement
  root.classList.add('theme-transition')
  clearTimeout(transitionTimer)
  transitionTimer = setTimeout(() => root.classList.remove('theme-transition'), 260)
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
