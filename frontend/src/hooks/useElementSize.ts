import { useEffect, useLayoutEffect, useState, type RefObject } from 'react'

/**
 * Width of an element, kept current with ResizeObserver (fallback when unavailable, e.g. tests).
 * Follows the ref to a new node: a view that renders an empty state and later the measured
 * element again (filters cleared) is observed again, not frozen at its last width.
 */
export function useElementWidth(ref: RefObject<HTMLElement | null>, fallback = 900): number {
  const [w, setW] = useState(fallback)
  const [node, setNode] = useState<HTMLElement | null>(null)
  // No deps on purpose: compare the ref after every render (cheap) to notice a new node.
  // It cannot loop: setNode runs only when the node actually changed.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useLayoutEffect(() => {
    if (ref.current !== node) setNode(ref.current)
  })
  useEffect(() => {
    if (!node) return
    const read = () => {
      const v = node.getBoundingClientRect().width
      if (v > 0) setW(Math.round(v))
    }
    read()
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(read)
    ro.observe(node)
    return () => ro.disconnect()
  }, [node])
  return w
}
