import { useEffect, useId, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { ArrowRight, CheckCircle2, Info } from 'lucide-react'
import toast from 'react-hot-toast'
import { analyticsApi, authApi, chatApi } from '@/services/api'
import { useAuthStore } from '@/store/authStore'
import { Button } from '@/components/ui/Button'
import { Skeleton } from '@/components/ui/Skeleton'
import { PageHeader } from '@/components/ui/PageHeader'
import { AuthField, FormAlert, PasswordToggle, validateFields, type FieldMessages } from '@/components/auth/AuthLayout'
import { getAuthErrorMessage } from '@/lib/authErrors'
import { formatCount } from '@/lib/caseMeta'
import { RESULTS_OPTIONS, getDefaultResults, setDefaultResults } from '@/lib/preferences'
import { version as APP_VERSION } from '../../package.json'

function Section({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  const id = useId()
  return (
    <section
      aria-labelledby={id}
      className="grid gap-x-10 gap-y-4 border-t border-border py-8 md:grid-cols-[220px_minmax(0,1fr)]"
    >
      <div>
        <h2 id={id} className="text-xs font-semibold uppercase tracking-[0.14em] text-foreground">
          {title}
        </h2>
        <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">{description}</p>
      </div>
      <div className="min-w-0">{children}</div>
    </section>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-1 border-b border-border/60 py-2.5 text-sm last:border-b-0 sm:grid-cols-[150px_minmax(0,1fr)] sm:gap-4">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="min-w-0 break-words text-foreground">{children}</dd>
    </div>
  )
}

const QUIET_LINK =
  'inline-flex items-center gap-1.5 rounded-sm text-sm font-medium text-interactive-ink underline decoration-interactive/40 hover:decoration-interactive decoration-1 underline-offset-4 hover:decoration-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring'

// ─── Security: change password ───────────────────────────────────────────────

const PW_MESSAGES: FieldMessages = {
  current_password: { valueMissing: 'Enter your current password.' },
  new_password: {
    valueMissing: 'Enter a new password.',
    tooShort: 'The new password must be at least 8 characters.',
  },
  confirm_password: { valueMissing: 'Re-enter the new password.' },
}

function ChangePasswordForm({ googleConnected }: { googleConnected: boolean }) {
  const [form, setForm] = useState({ current_password: '', new_password: '', confirm_password: '' })
  const [show, setShow] = useState({ current: false, next: false })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [serverError, setServerError] = useState<string | null>(null)
  const [done, setDone] = useState(false)
  const setTokens = useAuthStore((s) => s.setTokens)

  const mutation = useMutation({
    mutationFn: () => authApi.changePassword(form.current_password, form.new_password),
    onSuccess: (tokens) => {
      // Earlier sessions (including this tab's old tokens) are now invalid;
      // keep this one signed in with the tokens the server just issued.
      setTokens(tokens.access_token, tokens.refresh_token, tokens.user)
      setForm({ current_password: '', new_password: '', confirm_password: '' })
      setDone(true)
      toast.success('Password updated.')
    },
    onError: (err) =>
      setServerError(getAuthErrorMessage(err, 'Your password could not be updated. Please try again.')),
  })

  function update(field: keyof typeof form, value: string) {
    setForm((f) => ({ ...f, [field]: value }))
    setDone(false)
    setServerError(null)
    if (errors[field]) {
      setErrors((prev) => {
        const next = { ...prev }
        delete next[field]
        return next
      })
    }
  }

  const mismatch =
    form.confirm_password.length > 0 && form.new_password !== form.confirm_password
      ? 'The passwords don’t match.'
      : undefined

  function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (mutation.isPending) return
    const found = validateFields(e.currentTarget, PW_MESSAGES)
    if (!found.confirm_password && form.new_password !== form.confirm_password) {
      found.confirm_password = 'The passwords don’t match.'
    }
    setErrors(found)
    if (Object.keys(found).length === 0) mutation.mutate()
  }

  return (
    <div className="space-y-4">
      {googleConnected && (
        <p className="flex gap-2.5 rounded-md border border-border bg-accent/40 px-3.5 py-3 text-sm leading-relaxed text-muted-foreground">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-interactive-ink" aria-hidden="true" />
          <span>
            Your account signs in with Google. If you created it with Google, it has no separate
            ChronoLegal password — keep using “Continue with Google”. This form is for email-and-password
            sign-in.
          </span>
        </p>
      )}
      {serverError && <FormAlert title="Password not updated" message={serverError} />}
      {done && (
        <p role="status" className="flex items-center gap-2 text-sm font-medium text-foreground">
          <CheckCircle2 className="h-4 w-4 text-verify-supported" aria-hidden="true" /> Your password has been updated.
        </p>
      )}
      <form onSubmit={submit} noValidate className="grid gap-4">
        <AuthField
          id="current_password"
          label="Current password"
          type={show.current ? 'text' : 'password'}
          autoComplete="current-password"
          value={form.current_password}
          onChange={(e) => update('current_password', e.target.value)}
          required
          error={errors.current_password}
          trailing={<PasswordToggle visible={show.current} onToggle={() => setShow((s) => ({ ...s, current: !s.current }))} />}
        />
        <div className="grid gap-4 sm:grid-cols-2">
          <AuthField
            id="new_password"
            label="New password"
            type={show.next ? 'text' : 'password'}
            autoComplete="new-password"
            value={form.new_password}
            onChange={(e) => update('new_password', e.target.value)}
            required
            minLength={8}
            hint="At least 8 characters."
            error={errors.new_password}
            trailing={<PasswordToggle visible={show.next} onToggle={() => setShow((s) => ({ ...s, next: !s.next }))} />}
          />
          <AuthField
            id="confirm_password"
            label="Confirm new password"
            type={show.next ? 'text' : 'password'}
            autoComplete="new-password"
            value={form.confirm_password}
            onChange={(e) => update('confirm_password', e.target.value)}
            required
            error={errors.confirm_password ?? mismatch}
          />
        </div>
        <div>
          <Button type="submit" loading={mutation.isPending} disabled={mutation.isPending} className="w-full sm:w-auto">
            {mutation.isPending ? 'Updating…' : 'Update password'}
          </Button>
        </div>
      </form>
    </div>
  )
}

// ─── Page ────────────────────────────────────────────────────────────────────

export default function SettingsPage() {
  const { user: storedUser, setUser } = useAuthStore()
  // Fresh account details (also refreshes the copy kept for the sidebar).
  const me = useQuery({ queryKey: ['auth', 'me'], queryFn: authApi.me, staleTime: 60_000 })
  useEffect(() => {
    if (me.data) setUser(me.data)
  }, [me.data, setUser])
  const user = me.data ?? storedUser

  // Same queries and cache entries as the Dashboard.
  const analytics = useQuery({ queryKey: ['analytics', 'dashboard'], queryFn: analyticsApi.dashboard, staleTime: 60_000 })
  const conversations = useQuery({ queryKey: ['conversations'], queryFn: () => chatApi.getConversations(), staleTime: 30_000 })

  const [results, setResults] = useState(getDefaultResults)
  const [savedNote, setSavedNote] = useState<string | null>(null)
  function changeResults(n: number) {
    setResults(n)
    setSavedNote(setDefaultResults(n) ? 'Saved' : 'This browser blocked saving the preference.')
  }

  const convCount = conversations.data?.length
  const workspaceLoading = analytics.isLoading || conversations.isLoading

  return (
    <div className="mx-auto max-w-[960px] px-4 py-6 sm:px-6 md:px-8 md:py-8">
      <PageHeader
        eyebrow="Account & workspace"
        title="Settings"
        description="Manage your account, research preferences, and ChronoLegal workspace."
        className="pb-6"
      />

      <Section title="Account" description="Your account information.">
        {user ? (
          <div className="space-y-4">
            <div>
              <p className="font-serif text-lg font-semibold text-foreground">{user.full_name || user.username}</p>
              <p className="text-sm text-muted-foreground break-all">{user.email}</p>
            </div>
            <dl>
              <Row label="Username">{user.username}</Row>
              <Row label="Sign-in method">{user.google_connected ? 'Google account connected' : 'Email and password'}</Row>
              <Row label="Member since">
                {new Date(user.created_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' })}
              </Row>
            </dl>
            <Link to="/profile" className={QUIET_LINK}>
              View profile <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </div>
        ) : (
          <Skeleton className="h-28 rounded-lg" />
        )}
      </Section>

      <Section title="Research preferences" description="How ChronoLegal behaves when you research.">
        <dl>
          <div className="grid gap-2 py-1 text-sm sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center sm:gap-6">
            <div>
              <dt>
                <label htmlFor="pref-results" className="font-medium text-foreground">
                  Results per search
                </label>
              </dt>
              <p id="pref-results-help" className="mt-0.5 text-muted-foreground leading-relaxed">
                How many passages Search returns by default. You can still change it for a single search.
                Saved on this browser.
              </p>
            </div>
            <dd className="flex items-center gap-3">
              <select
                id="pref-results"
                aria-describedby="pref-results-help"
                value={results}
                onChange={(e) => changeResults(Number(e.target.value))}
                className="h-10 w-full rounded-md border border-border bg-card px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring sm:w-32"
              >
                {RESULTS_OPTIONS.map((n) => (
                  <option key={n} value={n}>
                    Top {n}
                  </option>
                ))}
              </select>
              <span aria-live="polite" className="min-w-[44px] text-xs text-muted-foreground">
                {savedNote}
              </span>
            </dd>
          </div>
        </dl>
      </Section>

      <Section title="Security" description="Keep your ChronoLegal account secure.">
        <ChangePasswordForm googleConnected={!!user?.google_connected} />
      </Section>

      <Section title="Your workspace" description="What’s in your research workspace right now.">
        {analytics.isError ? (
          <p className="text-sm text-muted-foreground">
            Workspace figures are unavailable right now.{' '}
            <button type="button" onClick={() => analytics.refetch()} className="font-medium text-interactive-ink hover:underline">
              Try again
            </button>
          </p>
        ) : (
          <div className="space-y-4">
            <dl className="grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-3">
              {[
                { label: 'Judgments', value: analytics.data?.total_cases },
                { label: 'Indexed passages', value: analytics.data?.total_embeddings },
                // From the shared conversations cache (the most recent page).
                { label: 'Recent conversations', value: convCount },
              ].map((s) => (
                <div key={s.label} className="flex flex-col-reverse">
                  <dt className="mt-0.5 text-xs text-muted-foreground">{s.label}</dt>
                  <dd className="font-serif text-2xl font-semibold text-foreground tabular-nums lining-nums">
                    {workspaceLoading || s.value === undefined ? (
                      <Skeleton className="h-7 w-16" />
                    ) : (
                      formatCount(s.value)
                    )}
                  </dd>
                </div>
              ))}
            </dl>
            <div className="flex flex-wrap gap-x-6 gap-y-2">
              <Link to="/knowledge-base" className={QUIET_LINK}>
                Open Knowledge Base <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
              <Link to="/chat" className={QUIET_LINK}>
                Continue research <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            </div>
          </div>
        )}
      </Section>

      <Section title="About ChronoLegal" description="Legal research grounded in evidence.">
        <dl>
          <Row label="Application">ChronoLegal — legal research platform</Row>
          <Row label="Version">{APP_VERSION}</Row>
          <Row label="Legal">
            <span className="flex flex-wrap gap-x-5 gap-y-1">
              <Link to="/privacy" className={QUIET_LINK}>Privacy policy</Link>
              <Link to="/terms" className={QUIET_LINK}>Terms of use</Link>
            </span>
          </Row>
        </dl>
      </Section>
    </div>
  )
}
