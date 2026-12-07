import type { Citation } from '@/types'

/** Citation chunk ids are "{case_id}__chunk_{n}" (see RAGPipeline). */
export function chunkIndexFromId(chunkId: string | null | undefined): number | null {
  const m = chunkId?.match(/__chunk_(\d+)$/)
  return m ? Number(m[1]) : null
}

/** First plausible 4-digit year in a date-ish string, if any. */
export function yearFrom(value: string | null | undefined): string | null {
  const m = value?.match(/\b(1[89]\d{2}|20\d{2})\b/)
  return m ? m[1] : null
}

/** Source view of the exact cited passage: the original PDF with the passage
 * highlighted (falls back to the judgment text when no PDF was kept). */
export function sourceHref(citation: Pick<Citation, 'case_id' | 'chunk_id' | 'case_name'>): string | null {
  if (!citation.case_id) return null
  const idx = chunkIndexFromId(citation.chunk_id)
  if (idx === null) return `/cases/${citation.case_id}`
  const name = citation.case_name ? `&name=${encodeURIComponent(citation.case_name)}` : ''
  return `/cases/${citation.case_id}/source?passage=${idx}${name}`
}

/** "【1】", "【1, 3】", "【1†L3-L8】" (gpt-oss "harmony" style) -> "[1]", "[1, 3]".
 * The backend normalises saved answers; this covers text while it streams
 * and answers saved before normalisation existed. Numbering is unchanged. */
export function normalizeCitationMarkers(text: string): string {
  if (!text || !text.includes('【')) return text
  return text.replace(/【\s*(\d{1,3}(?:\s*[,，]\s*\d{1,3})*)\s*(?:†[^】]*)?】/g, (_m, nums: string) =>
    `[${nums.split(/\s*[,，]\s*/).join(', ')}]`,
  )
}

/**
 * Saved conversations (GET /chat/conversations/{id}) return citations without `rank`:
 * the backend's conversation schema drops it, although the answer's [n] markers refer to
 * it (TODO_BACKEND B12). The backend numbers an answer's documents 1..k in the order it
 * stores them, so a missing rank is the 1-based position. A rank that is present is kept.
 */
export function withCitationRanks<T extends { citations?: Citation[] | null }>(message: T): T {
  if (!message.citations?.some((c) => typeof c.rank !== 'number')) return message
  return { ...message, citations: message.citations.map((c, i) => (typeof c.rank === 'number' ? c : { ...c, rank: i + 1 })) }
}
