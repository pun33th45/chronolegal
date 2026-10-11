import { useEffect } from 'react'

/** Platform-appropriate shortcut label for hints. */
export const SEARCH_SHORTCUT_LABEL =
  typeof navigator !== 'undefined' && /Mac|iPhone|iPad/i.test(navigator.platform) ? '⌘K' : 'Ctrl K'

/**
 * ⌘K / Ctrl+K focuses the page's own search box when it has one
 * ([data-primary-search], e.g. the dashboard), otherwise the top-bar search
 * ([data-global-search]).
 */
export function useSearchShortcut() {
  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key.toLowerCase() !== 'k' || !(e.metaKey || e.ctrlKey) || e.altKey || e.shiftKey) return
      const target =
        document.querySelector<HTMLInputElement>('[data-primary-search]') ??
        document.querySelector<HTMLInputElement>('[data-global-search]')
      if (!target) return
      e.preventDefault()
      target.focus()
      target.select()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])
}
