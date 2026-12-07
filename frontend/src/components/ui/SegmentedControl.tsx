import { type ReactNode, useRef } from 'react'
import { cn } from '@/utils/cn'

export interface Segment<T extends string> {
  value: T
  label: ReactNode
  icon?: ReactNode
  /** Accessible name when the label is icon-only. */
  ariaLabel?: string
  /** Tooltip explaining the option. */
  title?: string
}

/**
 * A small radio group styled as a pill switch (view switches, Timeline ⇄ Table).
 * Arrow keys move the selection, as with native radio buttons.
 */
export function SegmentedControl<T extends string>({
  value,
  onChange,
  segments,
  label,
  size = 'sm',
  className,
}: {
  value: T
  onChange: (v: T) => void
  segments: Segment<T>[]
  label: string
  size?: 'xs' | 'sm'
  className?: string
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([])
  const idx = segments.findIndex((s) => s.value === value)
  function onKeyDown(e: React.KeyboardEvent) {
    const d = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0
    if (!d) return
    e.preventDefault()
    const next = (idx + d + segments.length) % segments.length
    onChange(segments[next].value)
    refs.current[next]?.focus()
  }
  return (
    <div role="radiogroup" aria-label={label} onKeyDown={onKeyDown} className={cn('inline-flex rounded-lg border border-border bg-muted/60 p-0.5', className)}>
      {segments.map((s, i) => {
        const active = s.value === value
        return (
          <button
            key={s.value}
            ref={(el) => { refs.current[i] = el }}
            type="button"
            role="radio"
            aria-checked={active}
            aria-label={s.ariaLabel}
            title={s.title}
            tabIndex={active ? 0 : -1}
            onClick={() => onChange(s.value)}
            className={cn(
              'inline-flex items-center gap-1.5 rounded-md font-medium transition-colors duration-150',
              'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
              size === 'xs' ? 'px-2 py-0.5 text-xs' : 'px-2.5 py-1 text-[13px]',
              active ? 'bg-card text-foreground shadow-sm' : 'text-muted-foreground hover:text-foreground',
            )}
          >
            {s.icon}
            {s.label}
          </button>
        )
      })}
    </div>
  )
}
