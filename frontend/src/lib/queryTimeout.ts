/**
 * Rejects if `promise` hasn't settled within `ms`, so a section's loading
 * skeleton always ends in data or an error with Retry — never indefinitely
 * (the API client's own timeout is 120 s, React Query retries on top).
 */
export function withTimeout<T>(promise: Promise<T>, ms: number): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`Timed out after ${Math.round(ms / 1000)} s`)), ms)
    promise.then(
      (value) => {
        clearTimeout(timer)
        resolve(value)
      },
      (error) => {
        clearTimeout(timer)
        reject(error)
      },
    )
  })
}

/**
 * Dashboard sections: one retry, each attempt capped — at most ~13 s of
 * skeleton (6 s + retry delay + 6 s). Measured on the local backend with a
 * warm pool: each section endpoint answers in ~2 s (4 round trips of ~0.5 s
 * to Supabase), max 2.9 s over 25 runs, so 6 s is ~2× the worst steady-state
 * time. The first call after a backend restart can take longer (up to 6.9 s
 * for /search/filters while each connection prepares the statement); the
 * retry then lands on the prepared connection.
 */
export const SECTION_TIMEOUT_MS = 6_000
export const SECTION_RETRY = 1
