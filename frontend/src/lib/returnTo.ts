/**
 * Where to send a user after they sign in: the page they were trying to open.
 *
 * ProtectedRoute sends signed-out visitors to /login?next=<path>. Password
 * sign-in reads ?next directly. Google sign-in leaves the site, so the path is
 * also remembered in sessionStorage just before the redirect and picked up by
 * the callback page.
 *
 * Only same-site paths are accepted ("/compare?a=1"), never "//evil.com",
 * "https://…" or the auth pages themselves, so a crafted link can't turn
 * sign-in into an open redirect.
 */
const KEY = 'chronolegal-return-to'
const AUTH_PAGES = /^\/(?:login|register|auth\/)/

export function safeNext(raw: string | null | undefined): string | null {
  if (!raw) return null
  let path: string
  try {
    path = decodeURIComponent(raw)
  } catch {
    return null
  }
  if (!path.startsWith('/') || path.startsWith('//') || path.includes('\\')) return null
  if ([...path].some((ch) => ch.charCodeAt(0) < 0x20) || AUTH_PAGES.test(path)) return null
  return path
}

/** "/login?next=…" for a page the user tried to open. */
export function loginPathFor(path: string): string {
  const next = safeNext(path)
  return next && next !== '/dashboard' ? `/login?next=${encodeURIComponent(next)}` : '/login'
}

export function rememberNext(next: string | null): void {
  try {
    if (next) sessionStorage.setItem(KEY, next)
    else sessionStorage.removeItem(KEY)
  } catch {
    /* storage unavailable: the user lands on the dashboard instead */
  }
}

/** The remembered path (once), or null. */
export function takeRememberedNext(): string | null {
  try {
    const v = sessionStorage.getItem(KEY)
    sessionStorage.removeItem(KEY)
    return safeNext(v)
  } catch {
    return null
  }
}
