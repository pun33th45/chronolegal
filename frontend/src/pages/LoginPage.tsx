import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useAuthStore } from '@/store/authStore'
import { authApi } from '@/services/api'
import { Button } from '@/components/ui/Button'
import { AuthDivider, GoogleSignInButton, googleErrorMessage, useGoogleAvailable } from '@/components/auth/GoogleSignIn'
import {
  AUTH_SUBMIT_BUTTON,
  AUTH_SWITCH_LINK,
  AuthField,
  AuthHeading,
  FormAlert,
  PasswordToggle,
  validateFields,
  type FieldMessages,
} from '@/components/auth/AuthLayout'
import { getAuthErrorMessage } from '@/lib/authErrors'
import { safeNext, takeRememberedNext } from '@/lib/returnTo'
import toast from 'react-hot-toast'

const FIELD_MESSAGES: FieldMessages = {
  email: {
    valueMissing: 'Enter your email address.',
    typeMismatch: 'Enter a valid email address, like name@example.com.',
  },
  password: { valueMissing: 'Enter your password.' },
}

export default function LoginPage() {
  const navigate = useNavigate()
  const { setTokens } = useAuthStore()
  const [form, setForm] = useState({ email: '', password: '' })
  const [showPass, setShowPass] = useState(false)
  const [loading, setLoading] = useState(false)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState<{ title: string; message: string } | null>(null)
  const [searchParams, setSearchParams] = useSearchParams()
  // The page the user was trying to open (ProtectedRoute sets ?next=).
  const next = safeNext(searchParams.get('next'))
  const googleAvailable = useGoogleAvailable()
  // Set when Google sign-in matched an existing email/password account: the
  // user confirms that account's password once to link Google to it.
  const [googleLink, setGoogleLink] = useState<{ code: string; email: string } | null>(null)

  useEffect(() => {
    const oauthError = searchParams.get('oauth_error')
    if (oauthError) {
      setFormError({ title: "Couldn't sign in with Google", message: googleErrorMessage(oauthError) })
      const keep = new URLSearchParams(searchParams)
      keep.delete('oauth_error')
      // Google failed: keep the page the user was heading to for an email sign-in.
      const remembered = takeRememberedNext()
      if (remembered && !keep.get('next')) keep.set('next', remembered)
      setSearchParams(keep, { replace: true })
    }
  }, [searchParams, setSearchParams])

  useEffect(() => {
    const fragment = new URLSearchParams(window.location.hash.slice(1))
    const code = fragment.get('google_link')
    if (!code) return
    const email = fragment.get('email') ?? ''
    window.history.replaceState(null, '', window.location.pathname)
    setGoogleLink({ code, email })
    setForm((f) => ({ ...f, email }))
  }, [])

  function update(field: 'email' | 'password', value: string) {
    setForm((f) => ({ ...f, [field]: value }))
    if (fieldErrors[field]) {
      setFieldErrors((prev) => {
        const next = { ...prev }
        delete next[field]
        return next
      })
    }
  }

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (loading) return
    setFormError(null)
    const errors = validateFields(e.currentTarget, FIELD_MESSAGES)
    setFieldErrors(errors)
    if (Object.keys(errors).length > 0) return

    setLoading(true)
    try {
      const data = googleLink
        ? await authApi.googleLink(googleLink.code, form.password)
        : await authApi.login(form.email, form.password)
      setTokens(data.access_token, data.refresh_token, data.user)
      toast.success(googleLink ? 'Google account linked. Welcome back!' : 'Welcome back!')
      navigate(next ?? '/dashboard', { replace: true })
    } catch (err: unknown) {
      setFormError({
        title: googleLink ? "Couldn't link your account" : "Couldn't sign you in",
        message: getAuthErrorMessage(
          err,
          googleLink
            ? 'Something went wrong while linking your account. Please try again.'
            : 'Something went wrong while signing in. Please try again.',
        ),
      })
    } finally {
      setLoading(false)
    }
  }

  const registerHref = next ? `/register?next=${encodeURIComponent(next)}` : '/register'

  return (
    <>
      <AuthHeading
        eyebrow="Welcome back"
        title="Sign in to ChronoLegal"
        description="Continue your research where you left off."
      />

      {googleLink && (
        <div className="mb-6 rounded-md border border-interactive/25 border-l-[3px] border-l-interactive bg-interactive/[0.06] px-4 py-3 text-sm leading-relaxed text-muted-foreground">
          An account with <span className="font-medium text-foreground">{googleLink.email}</span> already
          exists. Enter its password once to link your Google account — afterwards you can sign in
          either way.
        </div>
      )}

      {formError && <FormAlert title={formError.title} message={formError.message} />}

      {!googleLink && googleAvailable && (
        <>
          <GoogleSignInButton next={next} />
          <AuthDivider label="or sign in with email" />
        </>
      )}

      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        <AuthField
          id="email"
          label="Email"
          type="email"
          autoComplete="email"
          inputMode="email"
          value={form.email}
          onChange={(e) => update('email', e.target.value)}
          placeholder="you@example.com"
          required
          readOnly={!!googleLink}
          error={fieldErrors.email}
        />

        <AuthField
          id="password"
          label="Password"
          type={showPass ? 'text' : 'password'}
          autoComplete="current-password"
          value={form.password}
          onChange={(e) => update('password', e.target.value)}
          placeholder="Enter your password"
          required
          error={fieldErrors.password}
          trailing={<PasswordToggle visible={showPass} onToggle={() => setShowPass(!showPass)} />}
        />

        <div className="pt-1">
          <Button type="submit" loading={loading} disabled={loading} className={AUTH_SUBMIT_BUTTON}>
            {loading ? (googleLink ? 'Linking account…' : 'Signing in…') : googleLink ? 'Link Google & Sign In' : 'Sign In'}
          </Button>
        </div>
      </form>

      {googleLink && (
        <button
          type="button"
          onClick={() => {
            setGoogleLink(null)
            setForm({ email: '', password: '' })
            setFieldErrors({})
            setFormError(null)
          }}
          className="mt-4 w-full rounded-md py-2 text-center text-sm text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          Cancel linking
        </button>
      )}

      <p className="mt-8 border-t border-border pt-6 text-center text-sm text-muted-foreground">
        New to ChronoLegal?{' '}
        <Link to={registerHref} className={AUTH_SWITCH_LINK}>
          Create an account
        </Link>
      </p>
    </>
  )
}

