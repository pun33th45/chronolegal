/**
 * Readable text for a FastAPI error `detail`: either a string, or (for a 422
 * validation error) a list of `{ loc, msg }` objects. Returns null when there
 * is nothing usable, so callers can fall back to their own message.
 */
export function errorDetailText(detail: unknown): string | null {
  if (typeof detail === 'string') return detail.trim() || null
  if (Array.isArray(detail)) {
    const messages = detail
      .map((d) => (d && typeof d === 'object' && typeof (d as { msg?: unknown }).msg === 'string' ? (d as { msg: string }).msg : null))
      .filter((m): m is string => !!m)
    if (messages.length) return messages.join('; ')
  }
  return null
}

/** errorDetailText for an axios-style error (`error.response.data.detail`). */
export function apiErrorText(error: unknown): string | null {
  return errorDetailText((error as { response?: { data?: { detail?: unknown } } } | null)?.response?.data?.detail)
}
