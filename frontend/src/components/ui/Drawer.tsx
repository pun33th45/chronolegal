import { useRef, type ReactNode } from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { X } from 'lucide-react'
import { cn } from '@/utils/cn'
import { useReturnFocus } from '@/hooks/useReturnFocus'

interface DrawerProps {
  open: boolean
  onClose: () => void
  title: ReactNode
  description?: ReactNode
  /** right: side panel (desktop details); bottom: sheet (mobile). */
  side?: 'right' | 'bottom'
  /** Non-modal keeps the page behind it usable (e.g. keep clicking graph nodes). */
  modal?: boolean
  children: ReactNode
  footer?: ReactNode
  className?: string
}

/**
 * Side panel / bottom sheet on Radix Dialog: focus is trapped while modal,
 * Escape closes, the title labels the panel for screen readers, and on close focus
 * returns to the control that opened it (or the last one used outside a non-modal panel).
 */
export function Drawer({ open, onClose, title, description, side = 'right', modal = true, children, footer, className }: DrawerProps) {
  const contentRef = useRef<HTMLDivElement>(null)
  const returnFocus = useReturnFocus(open, contentRef)
  return (
    <Dialog.Root open={open} onOpenChange={(v) => !v && onClose()} modal={modal}>
      <Dialog.Portal>
        {modal && <Dialog.Overlay className="fixed inset-0 z-overlay bg-structure/40 backdrop-blur-[1px] animate-fade-in" />}
        <Dialog.Content
          ref={contentRef}
          onCloseAutoFocus={returnFocus}
          onInteractOutside={(e) => { if (!modal) e.preventDefault() }}
          className={cn(
            'fixed z-drawer flex flex-col bg-card text-card-foreground shadow-lg outline-none',
            side === 'right' && 'inset-y-0 right-0 w-full max-w-md border-l border-border animate-slide-in-right',
            side === 'bottom' && 'inset-x-0 bottom-0 max-h-[85vh] rounded-t-2xl border-t border-border animate-fade-in',
            className,
          )}
        >
          {side === 'bottom' && <div className="mx-auto mt-2 h-1.5 w-10 rounded-full bg-muted-foreground/30" aria-hidden="true" />}
          <div className="flex items-start gap-3 border-b border-border px-5 py-4">
            <div className="min-w-0 flex-1">
              <Dialog.Title className="text-base font-semibold leading-snug text-foreground">{title}</Dialog.Title>
              {description ? (
                <Dialog.Description className="mt-1 text-sm text-muted-foreground">{description}</Dialog.Description>
              ) : (
                <Dialog.Description className="sr-only">Details panel</Dialog.Description>
              )}
            </div>
            <Dialog.Close
              aria-label="Close panel"
              className="-mr-1 flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </Dialog.Close>
          </div>
          <div className="flex-1 overflow-y-auto px-5 py-4">{children}</div>
          {footer && <div className="border-t border-border px-5 py-3">{footer}</div>}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
