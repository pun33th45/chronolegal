import * as RSelect from '@radix-ui/react-select'
import { Check, ChevronDown } from 'lucide-react'
import { cn } from '@/utils/cn'

export interface SelectOption {
  value: string
  label: string
}

// Radix Select reserves "" for "no value", so an "all" option uses a sentinel.
const EMPTY = '__all__'

/**
 * A styled select (Radix): keyboard and screen-reader behaviour of a native
 * select, with a popover that matches the design system. `value` "" is a
 * legitimate option (e.g. "All courts").
 */
export function SelectMenu({
  value,
  onChange,
  options,
  label,
  icon,
  className,
  disabled,
}: {
  value: string
  onChange: (value: string) => void
  options: SelectOption[]
  /** Accessible name; not shown (the current value is). */
  label: string
  icon?: React.ReactNode
  className?: string
  disabled?: boolean
}) {
  const enc = (v: string) => (v === '' ? EMPTY : v)
  return (
    <RSelect.Root value={enc(value)} onValueChange={(v) => onChange(v === EMPTY ? '' : v)} disabled={disabled}>
      <RSelect.Trigger
        aria-label={label}
        className={cn(
          'inline-flex h-10 w-full min-w-0 items-center gap-2 rounded-lg border border-input bg-card px-3 text-left text-sm text-foreground shadow-sm',
          'transition-colors hover:border-ring/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
          'data-[placeholder]:text-muted-foreground disabled:cursor-not-allowed disabled:opacity-50',
          className,
        )}
      >
        {icon && <span className="flex-shrink-0 text-muted-foreground" aria-hidden="true">{icon}</span>}
        <span className="min-w-0 flex-1 truncate">
          <RSelect.Value />
        </span>
        <RSelect.Icon>
          <ChevronDown className="h-4 w-4 flex-shrink-0 text-muted-foreground" aria-hidden="true" />
        </RSelect.Icon>
      </RSelect.Trigger>
      <RSelect.Portal>
        <RSelect.Content
          position="popper"
          sideOffset={6}
          className="z-dropdown max-h-[min(22rem,var(--radix-select-content-available-height))] min-w-[var(--radix-select-trigger-width)] overflow-hidden rounded-xl border border-border bg-popover text-popover-foreground shadow-lg animate-fade-in"
        >
          <RSelect.Viewport className="p-1">
            {options.map((o) => (
              <RSelect.Item
                key={o.value}
                value={enc(o.value)}
                className="relative flex cursor-pointer select-none items-center rounded-lg py-2 pl-8 pr-3 text-sm text-foreground outline-none data-[disabled]:pointer-events-none data-[highlighted]:bg-accent data-[disabled]:opacity-50"
              >
                <RSelect.ItemIndicator className="absolute left-2.5 inline-flex items-center">
                  <Check className="h-4 w-4 text-interactive-ink" aria-hidden="true" />
                </RSelect.ItemIndicator>
                <RSelect.ItemText>{o.label}</RSelect.ItemText>
              </RSelect.Item>
            ))}
          </RSelect.Viewport>
        </RSelect.Content>
      </RSelect.Portal>
    </RSelect.Root>
  )
}
