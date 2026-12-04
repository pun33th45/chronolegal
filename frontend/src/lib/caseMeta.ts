// Display helpers for case metadata. They never invent values: anything the
// backend didn't record comes back as null so callers show an honest fallback.

// Placeholder the upload pipeline stores when NER found no court.
const COURT_PLACEHOLDERS = new Set(['uploaded document'])

export function courtLabel(court: string | null | undefined): string | null {
  const c = court?.trim()
  return c && !COURT_PLACEHOLDERS.has(c.toLowerCase()) ? c : null
}

export function yearOf(judgmentDate: string | null | undefined): string | null {
  const m = judgmentDate?.match(/^(\d{4})/)
  return m ? m[1] : null
}

export function formatCount(n: number | null | undefined): string {
  return typeof n === 'number' ? n.toLocaleString('en-IN') : '—'
}

/**
 * Human-readable display title. When a judgment's stored name is only a raw
 * filename (no spaces, e.g. "minerva_mills_judgment.txt" — uploads where no
 * case title was detected), drop the extension and turn separators into
 * spaces. This only reformats the existing text; it never invents a title.
 */
export function displayCaseName(name: string | null | undefined): string {
  const n = (name ?? '').trim().replace(/\s+/g, ' ')
  if (!n) return 'Untitled judgment'
  // "Arnesh Kumar vs  State of Bihar" -> "Arnesh Kumar v. State of Bihar"
  if (/\s/.test(n) || !/[_-]/.test(n)) return n.replace(/\s(?:vs\.?|versus|v\/s\.?)\s/gi, ' v. ')
  return n
    .replace(/\.(pdf|docx?|txt)$/i, '')
    .split(/[_-]+/)
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ')
}

export function formatJudgmentDate(judgmentDate: string | null | undefined): string | null {
  if (!judgmentDate) return null
  const d = new Date(judgmentDate)
  return Number.isNaN(d.getTime())
    ? null
    : d.toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' })
}

/**
 * Display-only title case for people's names ("puneeth raj yadav" →
 * "Puneeth Raj Yadav"). Only first letters are raised; the rest of each word
 * is left as typed, so "McDonald" or "A.S." are unchanged. Never stored.
 */
export function titleCase(name: string | null | undefined): string {
  return (name ?? '')
    .trim()
    .split(/\s+/)
    .map((w) => (w ? w.charAt(0).toUpperCase() + w.slice(1) : w))
    .join(' ')
}

/** "Just now", "5 min ago", "3 h ago", "Yesterday", "4 days ago", or a short date. */
export function relativeTime(iso: string | null | undefined): string {
  if (!iso) return ''
  const then = new Date(iso).getTime()
  if (Number.isNaN(then)) return ''
  const mins = Math.round((Date.now() - then) / 60_000)
  if (mins < 1) return 'Just now'
  if (mins < 60) return `${mins} min ago`
  const hours = Math.round(mins / 60)
  if (hours < 24) return `${hours} h ago`
  const days = Math.round(hours / 24)
  if (days < 7) return days === 1 ? 'Yesterday' : `${days} days ago`
  return new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
}

/** "1978 – 2020", "1996", or null when no judgment dates are recorded. */
export function yearRange(from: string | null | undefined, to: string | null | undefined): string | null {
  const a = yearOf(from)
  const b = yearOf(to)
  if (!a && !b) return null
  if (!a || !b || a === b) return a ?? b
  return `${a} – ${b}`
}

// Labels the bench parser sometimes leaves inside a stored name ("P.N. Bench: Bhagwati").
const BENCH_LABEL = /\b(?:bench|coram|before)\s*:\s*/gi
// Designation markers, with the stray or doubled brackets seen in stored names:
// "(j)", "(cj)", "((cj)", "[CJI]".
const DESIGNATION = /[([]+\s*(?:hon'?ble\s+)?(?:c\.?\s?j\.?\s?i?|j)\.?\s*[)\]]+/gi
// A trailing ", J." / ", CJ" / ", CJI" designation. Only after a comma, so an initial
// such as "J. Chelameswar" is never touched.
const TRAILING_DESIGNATION = /,\s*(?:c\.?\s?j\.?\s?i?|j)\.?\s*$/i

/**
 * Bench names as they should be shown: removes "Bench:" labels, designation
 * markers and bracket noise, keeps initials, and drops empty entries and
 * duplicates (compared without case, dots or spaces). It only deletes noise;
 * it never invents, reorders or completes a name, so a surname-only entry
 * such as "Agrawal" stays as it is. Workaround for TODO_BACKEND B10.
 */
export function judgeNames(judges: readonly (string | null | undefined)[] | null | undefined): string[] {
  const out: string[] = []
  const seen = new Set<string>()
  for (const raw of judges ?? []) {
    let n = (raw ?? '').replace(BENCH_LABEL, ' ').replace(DESIGNATION, ' ').replace(TRAILING_DESIGNATION, '')
    if ((n.match(/\(/g)?.length ?? 0) !== (n.match(/\)/g)?.length ?? 0)) n = n.replace(/[()]/g, ' ')
    n = n.replace(/\s+/g, ' ').replace(/^[\s,;:.-]+|[\s,;:-]+$/g, '').trim()
    const key = n.toLowerCase().replace(/[.\s]/g, '')
    if (!key || seen.has(key)) continue
    seen.add(key)
    out.push(n)
  }
  return out
}
