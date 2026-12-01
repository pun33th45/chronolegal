// Research scope of the chat page, kept in the URL (?case=<id>&name=<label>)
// so it survives refreshes, follow-up questions and "New Research". The case
// id is what retrieval is filtered by; the name is display-only (the chat
// page replaces it with the judgment's real name once the case is loaded).

export interface CaseScope {
  id: string
  /** Label from the link that opened the chat; null when absent. */
  name: string | null
}

// Case ids are slugs such as "upload_<uuid>_<hash>" or corpus ids.
const CASE_ID = /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}$/

export function isValidCaseId(id: string): boolean {
  return CASE_ID.test(id)
}

/** The case scope named by the URL, or null for global research. A `case`
 * parameter that is present but malformed is returned as `{ invalid }` so the
 * page can report it instead of silently searching the whole corpus. */
export function parseCaseScope(params: URLSearchParams): CaseScope | { invalid: string } | null {
  const raw = params.get('case')
  if (raw === null) return null
  const id = raw.trim()
  if (!isValidCaseId(id)) return { invalid: raw }
  const name = params.get('name')?.trim() || null
  return { id, name }
}

/** Chat URL for a conversation (or a new one) in the given scope. */
export function chatHref(conversationId: string | null | undefined, scope: CaseScope | null): string {
  const path = conversationId ? `/chat/${encodeURIComponent(conversationId)}` : '/chat'
  if (!scope) return path
  const params = new URLSearchParams({ case: scope.id })
  if (scope.name) params.set('name', scope.name)
  return `${path}?${params.toString()}`
}

/** Starters for case-scoped research: neutral, so they fit any judgment. */
export const CASE_STARTERS = [
  'Summarize the court’s decision.',
  'What legal principles did the court establish?',
  'What reasoning supports the decision?',
]
