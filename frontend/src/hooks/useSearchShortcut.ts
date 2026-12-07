import { useEffect } from 'react'
import { usePaletteStore } from '@/store/paletteStore'

/** Platform-appropriate shortcut label for hints. */
export const SEARCH_SHORTCUT_LABEL =
  typeof navigator !== 'undefined' && /Mac|iPhone|iPad/i.test(navigator.platform) ? '⌘K' : 'Ctrl K'

/** ⌘K / Ctrl+K opens the command palette (cases, events, pages, search). */
export function useSearchShortcut() {
  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key.toLowerCase() !== 'k' || !(e.metaKey || e.ctrlKey) || e.altKey || e.shiftKey) return
      e.preventDefault()
      const { open, setOpen } = usePaletteStore.getState()
      setOpen(!open)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])
}
