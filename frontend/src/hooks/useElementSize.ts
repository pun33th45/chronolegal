import { useEffect, useState, type RefObject } from 'react'

/** Width of an element, kept current with ResizeObserver (fallback when unavailable, e.g. tests). */
export function useElementWidth(ref: RefObject<HTMLElement | null>, fallback = 900): number {
  const [w, setW] = useState(fallback)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const read = () => {
      const v = el.getBoundingClientRect().width
      if (v > 0) setW(Math.round(v))
    }
    read()
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(read)
    ro.observe(el)
    return () => ro.disconnect()
  }, [ref])
  return w
}
