/**
 * Search-result snippets. The API returns the whole retrieved passage and no
 * highlight spans (SearchResult.highlights is always empty — TODO_BACKEND),
 * so the page marks the user's own query words in the passage text and opens
 * the snippet where those words are densest. Nothing is reworded or invented:
 * the snippet is a slice of the stored passage.
 */

// Words that would light up every passage.
const STOP = new Set(
  ('a an and are as at be by for from has have in into is it its of on or that the this to was were what when ' +
    'where which who why how with under did does do can not no any all case cases court judgment judgments')
    .split(' '),
)

/** Distinct query words worth marking: ≥ 3 letters (or digits, e.g. "21"), stopwords dropped. */
export function queryTerms(query: string): string[] {
  const words = query.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? []
  const seen = new Set<string>()
  for (const w of words) {
    if (STOP.has(w)) continue
    if (w.length < 3 && !/^\d+$/.test(w)) continue
    seen.add(w)
  }
  return [...seen]
}

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/** Matches any term at a word start ("arrest" also marks "arrested"). */
export function termPattern(terms: string[]): RegExp | null {
  if (!terms.length) return null
  const alts = [...terms].sort((a, b) => b.length - a.length).map(escape)
  return new RegExp(`(?<![\\p{L}\\p{N}])(?:${alts.join('|')})[\\p{L}\\p{N}]*`, 'giu')
}

export type Segment = { text: string; match: boolean }

/** Splits text into plain and matched runs for rendering with <mark>. */
export function highlightSegments(text: string, terms: string[]): Segment[] {
  const re = termPattern(terms)
  if (!re || !text) return [{ text, match: false }]
  const out: Segment[] = []
  let last = 0
  for (const m of text.matchAll(re)) {
    const i = m.index ?? 0
    if (i > last) out.push({ text: text.slice(last, i), match: false })
    out.push({ text: m[0], match: true })
    last = i + m[0].length
  }
  if (last < text.length) out.push({ text: text.slice(last), match: false })
  return out
}

/**
 * A window of about `size` characters around the densest cluster of matches,
 * widened to word boundaries, with "…" where text was cut. Returns the whole
 * (whitespace-collapsed) passage when it is already short enough.
 */
export function snippetWindow(passage: string, terms: string[], size = 320): { text: string; clipped: boolean } {
  const text = passage.replace(/\s+/g, ' ').trim()
  if (text.length <= size) return { text, clipped: false }
  const re = termPattern(terms)
  const hits = re ? [...text.matchAll(re)].map((m) => m.index ?? 0) : []
  let start = 0
  if (hits.length) {
    // Most matches inside one window; earliest wins ties.
    let best = 0
    let bestCount = 0
    for (let i = 0; i < hits.length; i++) {
      let j = i
      while (j + 1 < hits.length && hits[j + 1] - hits[i] < size * 0.8) j++
      if (j - i + 1 > bestCount) {
        bestCount = j - i + 1
        best = hits[i]
      }
    }
    start = Math.max(0, best - Math.round(size * 0.2))
  }
  let end = Math.min(text.length, start + size)
  start = Math.max(0, end - size)
  if (start > 0) {
    const sp = text.indexOf(' ', start)
    if (sp !== -1 && sp < start + 30) start = sp + 1
  }
  if (end < text.length) {
    const sp = text.lastIndexOf(' ', end)
    if (sp > end - 30) end = sp
  }
  return { text: `${start > 0 ? '… ' : ''}${text.slice(start, end)}${end < text.length ? ' …' : ''}`, clipped: true }
}
