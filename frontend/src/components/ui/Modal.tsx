import { type ReactNode } from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { X } from 'lucide-react'
import { motion, AnimatePresence } from 'framer-motion'
import { cn } from '@/lib/utils'
import { Button } from './Button'

interface ModalProps {
  open: boolean
  onClose: () => void
  title?: string
  description?: string
  children: ReactNode
  className?: string
  size?: 'sm' | 'md' | 'lg' | 'xl' | '2xl'
  /** Optional row pinned below the scrolling body (e.g. actions). */
  footer?: ReactNode
}

const sizeMap = {
  sm: 'max-w-sm',
  md: 'max-w-md',
  lg: 'max-w-lg',
  xl: 'max-w-2xl',
  '2xl': 'max-w-4xl',
}

// Centering is done by framer-motion (x/y below), not Tailwind's
// -translate-*: motion writes its own inline transform while animating,
// which silently replaced the translate classes and pushed every dialog's
// top-left corner to the screen centre (bottom-right, partly off-screen).
const HIDDEN = { opacity: 0, scale: 0.97, x: '-50%', y: '-48%' }
const SHOWN = { opacity: 1, scale: 1, x: '-50%', y: '-50%' }

export function Modal({
  open,
  onClose,
  title,
  description,
  children,
  className,
  size = 'md',
  footer,
}: ModalProps) {
  // Large dialogs scroll their body under a fixed, divided header.
  const divided = size === 'xl' || size === '2xl'
  const hasHeader = Boolean(title || description)
  return (
    <Dialog.Root open={open} onOpenChange={(v) => !v && onClose()}>
      <AnimatePresence>
        {open && (
          <Dialog.Portal forceMount>
            <Dialog.Overlay asChild>
              <motion.div
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                className="fixed inset-0 z-50 bg-structure/60 backdrop-blur-sm"
              />
            </Dialog.Overlay>
            <Dialog.Content asChild>
              <motion.div
                initial={HIDDEN}
                animate={SHOWN}
                exit={HIDDEN}
                transition={{ duration: 0.18, ease: 'easeOut' }}
                className={cn(
                  'fixed left-1/2 top-1/2 z-50 flex w-[calc(100%-2rem)] flex-col',
                  'max-h-[calc(100dvh-2rem)] rounded-xl border border-border bg-background shadow-2xl',
                  'focus:outline-none',
                  sizeMap[size],
                  className,
                )}
              >
                {hasHeader && (
                  <div className={cn('shrink-0 px-6 pt-6 pr-14', divided ? 'border-b border-border pb-4' : 'pb-0')}>
                    {title && (
                      <Dialog.Title className="text-lg font-semibold text-foreground">
                        {title}
                      </Dialog.Title>
                    )}
                    {description && (
                      <Dialog.Description className="mt-1 text-sm text-muted-foreground">
                        {description}
                      </Dialog.Description>
                    )}
                  </div>
                )}
                <div className={cn('min-h-0 flex-1 overflow-y-auto px-6 pb-6', !hasHeader ? 'pt-6' : divided ? 'pt-5' : 'pt-4')}>
                  {children}
                </div>
                {footer && <div className="shrink-0 border-t border-border px-6 py-3">{footer}</div>}
                <Dialog.Close asChild>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    className="absolute right-4 top-4 text-muted-foreground hover:text-foreground"
                    aria-label="Close"
                  >
                    <X className="h-4 w-4" />
                  </Button>
                </Dialog.Close>
              </motion.div>
            </Dialog.Content>
          </Dialog.Portal>
        )}
      </AnimatePresence>
    </Dialog.Root>
  )
}
