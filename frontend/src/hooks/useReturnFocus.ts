import { useCallback, useEffect, useLayoutEffect, useRef, type RefObject } from 'react'

type Focusable = HTMLElement | SVGElement

/**
 * Focus return for a controlled Radix Dialog that has no Dialog.Trigger (Radix only
 * restores focus to its own trigger, so without this focus falls to <body> on close).
 *
 * Remembers the element that had focus when the dialog opened and, while it stays open,
 * the last element focused outside it (a non-modal drawer lets the user move on to
 * another timeline node or table row). Pass the returned handler as onCloseAutoFocus.
 */
export function useReturnFocus(open: boolean, contentRef: RefObject<HTMLElement | null>) {
  const last = useRef<Focusable | null>(null)

  // Layout effect: runs before Radix moves focus into the content.
  useLayoutEffect(() => {
    if (!open) return
    const a = document.activeElement
    last.current = a && a !== document.body && (a instanceof HTMLElement || a instanceof SVGElement) ? a : null
  }, [open])

  useEffect(() => {
    if (!open) return
    const onFocusIn = (e: FocusEvent) => {
      const t = e.target
      if (!(t instanceof HTMLElement || t instanceof SVGElement) || contentRef.current?.contains(t)) return
      // Content that autofocuses on mount can take focus before the ref is attached, so
      // also skip anything inside a dialog; and Radix's modal focus guards, which take
      // focus for a moment and are removed on close.
      if (t.closest('[role="dialog"]') || t.hasAttribute('data-radix-focus-guard')) return
      last.current = t
    }
    document.addEventListener('focusin', onFocusIn)
    return () => document.removeEventListener('focusin', onFocusIn)
  }, [open, contentRef])

  return useCallback((e: Event) => {
    const el = last.current
    last.current = null
    if (el?.isConnected) {
      e.preventDefault()
      el.focus({ preventScroll: true })
    }
  }, [])
}
