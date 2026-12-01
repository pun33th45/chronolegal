import type { LegalCaseSummary } from '@/types'

/** The deletion policy, as the backend enforces it (cases._can_delete): the
 * knowledge base is shared for reading, but a judgment may be deleted only by
 * the user who uploaded it or by an administrator. */
export const DELETE_POLICY = 'Only the person who uploaded this judgment, or an administrator, can delete it.'

/** Whether the signed-in user may delete this judgment. The server computes
 * `can_delete` per user with the same rule it uses to authorise DELETE; a
 * missing flag means "not allowed", never "allowed". */
export function canDeleteJudgment(c: Pick<LegalCaseSummary, 'can_delete'>): boolean {
  return c.can_delete === true
}
