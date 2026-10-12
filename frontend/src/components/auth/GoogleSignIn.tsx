import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { authApi } from '@/services/api'
import { Spinner } from '@/components/ui/Spinner'
import { rememberNext } from '@/lib/returnTo'

// User-facing messages for the fixed error codes the backend's Google
// callback can return in ?oauth_error= (see auth.py / google_auth_service.py).
export const GOOGLE_ERROR_MESSAGES: Record<string, string> = {
  cancelled: 'Google sign-in was cancelled.',
  expired: 'Your Google sign-in took too long. Please try again.',
  invalid_state: "Google sign-in couldn't be verified. Please try again.",
  email_not_verified: "Your Google account's email address isn't verified.",
  account_conflict: 'This email is already linked to a different Google account.',
  account_disabled: 'This account has been disabled.',
  unavailable: "Couldn't reach Google. Please try again in a moment.",
  not_configured: "Google sign-in isn't available right now.",
  failed: 'Google sign-in failed. Please try again.',
}

export function googleErrorMessage(code: string | null): string {
  return (code && GOOGLE_ERROR_MESSAGES[code]) || GOOGLE_ERROR_MESSAGES.failed
}

function GoogleLogo() {
  // Official multicolor "G" mark.
  return (
    <svg viewBox="0 0 48 48" className="w-[18px] h-[18px]" aria-hidden="true">
      <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
      <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
      <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
    </svg>
  )
}

/** Quiet divider between Google and the email form. */
export function AuthDivider({ label }: { label: string }) {
  return (
    <div className="my-6 flex items-center gap-3" role="separator" aria-label={label}>
      <div className="h-px flex-1 bg-[#E6DFD1]" />
      <span className="text-[12px] text-[#8B93A3]">{label}</span>
      <div className="h-px flex-1 bg-[#E6DFD1]" />
    </div>
  )
}

/**
 * The primary sign-in action: full width, first, with Google's light-theme
 * branding (white fill, multicolor G) and extra weight from its size and
 * shadow. Shows a loading state while the browser leaves for Google; if the
 * user comes back with the Back button (page restored from the bfcache) the
 * button resets. Before leaving it remembers where the user was heading, so
 * the callback can return them there.
 *
 * Shown by default — while /auth/providers loads and even if that check
 * fails (a cold backend must not erase a core sign-in option); hidden only
 * when the backend explicitly says google: false. Returns null then, and the
 * caller drops its divider (see useGoogleAvailable).
 */
export function GoogleSignInButton({ label = 'Continue with Google', next }: { label?: string; next?: string | null }) {
  const [redirecting, setRedirecting] = useState(false)
  const { isError } = useProviders()

  useEffect(() => {
    const reset = (e: PageTransitionEvent) => e.persisted && setRedirecting(false)
    window.addEventListener('pageshow', reset)
    return () => window.removeEventListener('pageshow', reset)
  }, [])

  if (!useGoogleAvailable()) return null
  return (
    <>
      <a
        href={authApi.googleSignInUrl}
        onClick={(e) => {
          if (redirecting) {
            e.preventDefault()
            return
          }
          rememberNext(next ?? null)
          setRedirecting(true)
        }}
        aria-disabled={redirecting}
        aria-busy={redirecting}
        aria-describedby={isError ? 'google-signin-status' : undefined}
        className="inline-flex h-12 w-full items-center justify-center gap-3 rounded-md border border-[#CFC7B8] bg-white text-[15px] font-semibold text-[#1F1F1F] shadow-[0_1px_2px_rgba(15,27,61,0.06),0_4px_12px_-4px_rgba(15,27,61,0.12)] transition-[background-color,border-color,box-shadow] duration-150 hover:border-[#B9B09F] hover:bg-[#FBFAF7] hover:shadow-[0_1px_2px_rgba(15,27,61,0.08),0_6px_16px_-4px_rgba(15,27,61,0.16)] focus-visible:border-legal-navy focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-[#C8A951]/40 aria-disabled:cursor-progress aria-disabled:opacity-80"
      >
        {redirecting ? <Spinner size="sm" /> : <GoogleLogo />}
        {redirecting ? 'Connecting to Google…' : label}
      </a>
      {isError && (
        <p id="google-signin-status" className="mt-2.5 text-center text-[13px] text-muted-foreground">
          Google sign-in may be temporarily unavailable — you can also use email below.
        </p>
      )}
    </>
  )
}

function useProviders() {
  return useQuery({ queryKey: ['auth-providers'], queryFn: authApi.providers, staleTime: Infinity, retry: false })
}

/** False only when the backend explicitly reports Google sign-in is off. */
export function useGoogleAvailable(): boolean {
  const { data, isSuccess } = useProviders()
  return !(isSuccess && !data?.google)
}
