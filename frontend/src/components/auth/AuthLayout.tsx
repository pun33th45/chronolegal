import { forwardRef, type InputHTMLAttributes, type ReactNode } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { MotionConfig, motion } from 'framer-motion'
import { AlertCircle, Eye, EyeOff } from 'lucide-react'
import { cn } from '@/lib/utils'

// Shared shell for /login and /register: a layout route, so switching
// between the two keeps the brand panel in place and only the form fades.
// Purely visual — all auth logic stays in the pages.

const LOGO_ALT = 'ChronoLegal — Legal Research Platform'

// Both columns start their content at the same offset below their 4rem top
// row, so the brand headline and the form heading line up; roughly centred on
// tall screens, never closer than 1.5rem to the logo row on short ones.
const CONTENT_OFFSET = 'max(1.5rem, calc((100vh - 44rem) / 2 - 4rem))'

// The form's submit button: the screen's one filled primary action (Google,
// above it, is the bordered secondary).
export const AUTH_SUBMIT_BUTTON = 'h-11 w-full text-[15px] font-semibold disabled:opacity-70'

// The "Create an account" / "Sign in" switch link under each form.
export const AUTH_SWITCH_LINK =
  'inline-block rounded-sm py-1.5 font-medium text-interactive-ink underline decoration-interactive/40 decoration-1 underline-offset-4 transition-colors hover:decoration-interactive hover:decoration-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring'

const fade = { initial: { opacity: 0 }, animate: { opacity: 1 }, transition: { duration: 0.18, ease: 'easeOut' } } as const

export function AuthLayout() {
  const location = useLocation()
  return (
    <MotionConfig reducedMotion="user">
      <motion.div {...fade} className="min-h-screen bg-card md:grid md:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:grid-cols-[44%_minmax(0,1fr)]">
        <BrandPanel />
        <main className="flex min-h-screen flex-col px-5 pb-12 sm:px-10">
          {/* Logo above the form when the brand panel is hidden (< 768px). */}
          <div className="flex h-16 items-center justify-center md:invisible">
            <img src="/chronolegal-logo.png" alt={LOGO_ALT} className="h-9 w-auto object-contain md:hidden dark:hidden" />
            <img src="/chronolegal-logo-light.png" alt={LOGO_ALT} className="hidden h-9 w-auto object-contain dark:block md:dark:hidden" />
          </div>
          <div className="flex flex-1 justify-center" style={{ paddingTop: CONTENT_OFFSET }}>
            <motion.div key={location.pathname} {...fade} className="w-full max-w-[400px]">
              <Outlet />
            </motion.div>
          </div>
        </main>
      </motion.div>
    </MotionConfig>
  )
}

function BrandPanel() {
  return (
    <aside className="brand-surface hidden md:flex md:sticky md:top-0 md:h-screen flex-col border-r border-structure-border px-8 text-structure-foreground lg:px-12 xl:px-16">
      <div className="flex h-16 shrink-0 items-center">
        <img src="/chronolegal-logo-light.png" alt={LOGO_ALT} className="h-10 w-auto object-contain" />
      </div>
      <div className="max-w-[460px]" style={{ paddingTop: CONTENT_OFFSET }}>
        <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-structure-indicator">Legal Research Platform</p>
        <h2 className="mt-3 font-serif text-[1.75rem] lg:text-[2.25rem] xl:text-[2.6rem] font-semibold leading-[1.12] text-structure-foreground">
          Legal research,
          <br />
          grounded in the law.
        </h2>
        <p className="mt-4 text-[15px] leading-relaxed text-structure-muted">
          Ask questions of the judgments you upload and get answers that cite the exact passages they come from.
        </p>
        <CitedAnswerPreview />
        <p className="mt-6 font-serif text-[17px] italic text-structure-foreground/90">Research with evidence. Not assumptions.</p>
      </div>
    </aside>
  )
}

/** A small, static example of what an answer looks like, labelled "Example"
 *  on screen: a question, a short grounded answer and its citation. Content
 *  is from D.K. Basu v. State of West Bengal (1996), requirements (1)–(3)
 *  for every arrest. */
function CitedAnswerPreview() {
  return (
    <figure
      aria-label="Example: a question and an answer citing D.K. Basu v. State of West Bengal, 1996"
      className="mt-8 rounded-xl border border-structure-border bg-structure-raised p-5 shadow-lg"
    >
      <div className="flex items-center justify-between gap-3">
        <p className="text-[11px] font-medium uppercase tracking-[0.14em] text-structure-muted">You asked</p>
        <span className="rounded-full border border-structure-border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-structure-muted">
          Example
        </span>
      </div>
      <p className="mt-1.5 text-[15px] font-medium leading-snug text-structure-foreground">
        What must police do when they arrest someone?
      </p>
      <div className="my-4 h-px bg-structure-border" />
      <p className="text-[14px] leading-relaxed text-structure-foreground/85">
        Officers must carry clear identification, prepare an arrest memo attested by a witness, and let a friend or
        relative know where the person is held.
        <sup className="ml-0.5 rounded bg-structure-ring/15 px-1 text-[10px] font-semibold text-structure-ring">1</sup>
      </p>
      <figcaption className="mt-4 inline-flex max-w-full items-start gap-2 rounded-2xl border border-structure-border bg-structure-accent py-1 pl-1 pr-3 text-[12px] leading-5 text-structure-muted">
        <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-structure-ring/20 text-[10px] font-semibold text-structure-ring">1</span>
        <span>
          <span className="font-medium text-structure-foreground">D.K. Basu v. State of West Bengal</span>, 1996
        </span>
      </figcaption>
    </figure>
  )
}

export function AuthHeading({ eyebrow, title, description }: { eyebrow: string; title: string; description: string }) {
  return (
    <div className="mb-7">
      <p className="eyebrow">{eyebrow}</p>
      <h1 className="mt-3 font-serif text-[1.75rem] lg:text-[2rem] font-semibold leading-tight text-foreground">
        {title}
      </h1>
      <p className="mt-2 text-[15px] leading-relaxed text-muted-foreground">{description}</p>
    </div>
  )
}

interface AuthFieldProps extends InputHTMLAttributes<HTMLInputElement> {
  id: string
  label: string
  hint?: string
  error?: string
  trailing?: ReactNode
}

export const AuthField = forwardRef<HTMLInputElement, AuthFieldProps>(
  ({ id, label, hint, error, trailing, className, ...props }, ref) => {
    const hintId = hint ? `${id}-help` : undefined
    const errorId = error ? `${id}-error` : undefined
    const describedBy = [errorId, hintId].filter(Boolean).join(' ') || undefined
    return (
      <div>
        <label htmlFor={id} className="mb-2 block text-[13px] font-medium text-foreground">
          {label}
        </label>
        <div className="relative">
          <input
            ref={ref}
            id={id}
            aria-invalid={error ? true : undefined}
            aria-describedby={describedBy}
            className={cn(
              'h-12 w-full rounded-md border bg-surface-sunken px-3.5 text-[15px] text-foreground placeholder:text-muted-foreground/80',
              'transition-[border-color,box-shadow,background-color] duration-150',
              'focus:outline-none focus:bg-card focus:border-ring focus:ring-[3px] focus:ring-ring/25',
              'read-only:opacity-70',
              error ? 'border-destructive/70 focus:border-destructive focus:ring-destructive/15' : 'border-input/60 hover:border-input',
              trailing && 'pr-12',
              className,
            )}
            {...props}
          />
          {trailing && <div className="absolute inset-y-0 right-1.5 flex items-center">{trailing}</div>}
        </div>
        {error && (
          <p id={errorId} className="mt-2 flex items-start gap-1.5 text-[13px] text-destructive">
            <AlertCircle className="mt-[1px] h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span>{error}</span>
          </p>
        )}
        {hint && (
          <p id={hintId} className="mt-2 text-[13px] leading-snug text-muted-foreground">
            {hint}
          </p>
        )}
      </div>
    )
  },
)
AuthField.displayName = 'AuthField'

export function PasswordToggle({ visible, onToggle }: { visible: boolean; onToggle: () => void }) {
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-label={visible ? 'Hide password' : 'Show password'}
      aria-pressed={visible}
      className="flex h-9 w-9 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      {visible ? <EyeOff className="h-4 w-4" aria-hidden="true" /> : <Eye className="h-4 w-4" aria-hidden="true" />}
    </button>
  )
}

export function FormAlert({ title, message }: { title: string; message: string }) {
  return (
    <motion.div
      role="alert"
      initial={{ opacity: 0, y: -4 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.18 }}
      className="mb-6 flex gap-3 rounded-md border border-destructive/25 border-l-[3px] border-l-destructive bg-destructive/[0.04] px-4 py-3"
    >
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-destructive" aria-hidden="true" />
      <div className="text-sm leading-relaxed">
        <p className="font-medium text-foreground">{title}</p>
        <p className="text-muted-foreground">{message}</p>
      </div>
    </motion.div>
  )
}

type ValidityKey = 'valueMissing' | 'typeMismatch' | 'tooShort' | 'patternMismatch'
export type FieldMessages = Record<string, Partial<Record<ValidityKey, string>>>

/**
 * Runs the inputs' own HTML constraints (required, type, minLength, pattern —
 * unchanged from before) and returns inline messages instead of the browser's
 * native bubbles. Focuses the first invalid field.
 */
export function validateFields(form: HTMLFormElement, messages: FieldMessages): Record<string, string> {
  const errors: Record<string, string> = {}
  let first: HTMLInputElement | null = null
  for (const id of Object.keys(messages)) {
    const el = form.querySelector<HTMLInputElement>(`#${id}`)
    if (!el || el.validity.valid) continue
    const key = (Object.keys(messages[id]) as ValidityKey[]).find((k) => el.validity[k])
    errors[id] = (key && messages[id][key]) || el.validationMessage
    first ??= el
  }
  first?.focus()
  return errors
}
