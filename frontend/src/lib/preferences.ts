// Research preferences saved on this browser (localStorage). Only settings
// that the app actually reads belong here.

const RESULTS_KEY = 'chronolegal.search.defaultResults'

export const RESULTS_OPTIONS = [5, 10, 20, 30, 50] as const
const DEFAULT_RESULTS = 10

/** How many results Search returns unless changed for a single search. */
export function getDefaultResults(): number {
  try {
    const v = Number(localStorage.getItem(RESULTS_KEY))
    return (RESULTS_OPTIONS as readonly number[]).includes(v) ? v : DEFAULT_RESULTS
  } catch {
    return DEFAULT_RESULTS // storage blocked (private mode etc.)
  }
}

/** Returns false if the browser refused to store it. */
export function setDefaultResults(n: number): boolean {
  try {
    localStorage.setItem(RESULTS_KEY, String(n))
    return true
  } catch {
    return false
  }
}
