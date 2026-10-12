import type { QueryClient, QueryKey } from '@tanstack/react-query'
import type { AnalyticsDashboard, CaseStats, LegalCaseSummary } from '@/types'

/**
 * Targeted React Query cache updates for judgment mutations, so a delete or an
 * upload updates every screen that shows judgments without refetching them all.
 *
 * Cached lists of judgments live under ['knowledge-base', …] and ['cases', …]
 * (Dashboard "recent", Profile "mine"); counts under ['knowledge-base-count', …];
 * corpus totals under ['analytics', 'dashboard'] and the dashboard's
 * ['cases', 'stats'] (covered by the ['cases'] prefix for snapshots/staleness);
 * the Analytics page's charts under ['analytics', 'insights'] (marked stale).
 */

const LIST_KEYS: QueryKey[] = [['knowledge-base'], ['cases']]
const COUNT_KEY: QueryKey = ['knowledge-base-count']
const STATS_KEY: QueryKey = ['analytics', 'dashboard']
const CASE_STATS_KEY: QueryKey = ['cases', 'stats']
export const INSIGHTS_KEY: QueryKey = ['analytics', 'insights']
const AFFECTED: QueryKey[] = [...LIST_KEYS, COUNT_KEY, STATS_KEY, INSIGHTS_KEY]

export type CacheSnapshot = [QueryKey, unknown][]

const isCaseList = (v: unknown): v is LegalCaseSummary[] =>
  Array.isArray(v) && v.every((c) => c && typeof c === 'object' && 'case_id' in c)

/**
 * Removes a judgment from every cached list and adjusts the counts by exactly
 * what it contributed (−1 judgment, −chunk_count passages). Returns a snapshot
 * of everything it touched, for rollback.
 */
export async function removeCaseOptimistically(qc: QueryClient, c: LegalCaseSummary): Promise<CacheSnapshot> {
  // Don't let a request already in flight overwrite the optimistic state.
  await Promise.all(AFFECTED.map((queryKey) => qc.cancelQueries({ queryKey })))
  const snapshot: CacheSnapshot = AFFECTED.flatMap((queryKey) => qc.getQueriesData({ queryKey }))

  for (const queryKey of LIST_KEYS) {
    qc.setQueriesData<unknown>({ queryKey }, (old: unknown) =>
      isCaseList(old) ? old.filter((x) => x.case_id !== c.case_id) : old,
    )
  }
  // Only counts whose list actually contained it would be exact; a filtered
  // count (search / court) may not include it, so adjust only unfiltered ones.
  for (const [key, value] of qc.getQueriesData<number>({ queryKey: COUNT_KEY })) {
    const filters = (key[1] ?? {}) as { q?: string; court?: string }
    if (typeof value === 'number' && !filters.q && !filters.court) qc.setQueryData(key, Math.max(0, value - 1))
  }
  qc.setQueryData<AnalyticsDashboard>(STATS_KEY, (old) =>
    old
      ? {
          ...old,
          total_cases: Math.max(0, old.total_cases - 1),
          total_embeddings: Math.max(0, old.total_embeddings - (c.chunk_count ?? 0)),
        }
      : old,
  )
  qc.setQueryData<CaseStats>(CASE_STATS_KEY, (old) =>
    old
      ? {
          ...old,
          total_judgments: Math.max(0, old.total_judgments - 1),
          total_passages: Math.max(0, old.total_passages - (c.chunk_count ?? 0)),
        }
      : old,
  )
  // Detail views of the deleted judgment.
  for (const key of [['case', c.case_id], ['case-summary', c.case_id], ['case-chunks', c.case_id], ['case-chunks-count', c.case_id]]) {
    qc.removeQueries({ queryKey: key })
  }
  return snapshot
}

/** Puts back exactly what removeCaseOptimistically changed. */
export function restoreSnapshot(qc: QueryClient, snapshot: CacheSnapshot) {
  for (const [key, data] of snapshot) qc.setQueryData(key, data)
}

/**
 * After the server confirms a mutation: refetch only what is on screen now
 * (so a page of results back-fills), and mark everything else stale so it
 * refreshes in the background the next time it is shown — no refetch cascade.
 */
export function reconcileAfterMutation(qc: QueryClient, active: QueryKey[] = []) {
  for (const queryKey of AFFECTED) qc.invalidateQueries({ queryKey, refetchType: 'none' })
  for (const queryKey of active) qc.refetchQueries({ queryKey, type: 'active' })
}

/**
 * Processing finished (the server reported "done"): totals change by exactly
 * one judgment and its chunk count. Lists and court filters are marked stale
 * so they refresh in the background the next time they are shown.
 */
export function recordUploadCompleted(qc: QueryClient, chunkCount: number) {
  qc.setQueryData<AnalyticsDashboard>(STATS_KEY, (old) =>
    old ? { ...old, total_cases: old.total_cases + 1, total_embeddings: old.total_embeddings + chunkCount } : old,
  )
  qc.setQueryData<CaseStats>(CASE_STATS_KEY, (old) =>
    old
      ? {
          ...old,
          total_judgments: old.total_judgments + 1,
          total_passages: old.total_passages + chunkCount,
          last_indexed_at: new Date().toISOString(),
        }
      : old,
  )
  for (const [key, value] of qc.getQueriesData<number>({ queryKey: COUNT_KEY })) {
    const filters = (key[1] ?? {}) as { q?: string; court?: string }
    if (typeof value === 'number' && !filters.q && !filters.court) qc.setQueryData(key, value + 1)
  }
  for (const queryKey of [...AFFECTED, ['search-filters']]) qc.invalidateQueries({ queryKey, refetchType: 'none' })
}

/**
 * Puts a newly added judgment at the top of the cached "most recent" first
 * pages (Knowledge Base default view, Dashboard recently indexed, Profile),
 * so it is visible immediately; the background refresh then confirms it.
 */
export function insertNewCase(qc: QueryClient, c: LegalCaseSummary) {
  const prepend = (old: unknown, size: number) =>
    isCaseList(old) && !old.some((x) => x.case_id === c.case_id) ? [c, ...old].slice(0, size) : old
  for (const [key, old] of qc.getQueriesData({ queryKey: ['knowledge-base'] })) {
    const p = (key[1] ?? {}) as { page?: number; page_size?: number; q?: string; court?: string; sort_by?: string }
    if ((p.page ?? 1) === 1 && !p.q && !p.court && (p.sort_by ?? 'recent') === 'recent') qc.setQueryData(key, prepend(old, p.page_size ?? 20))
  }
  qc.setQueryData(['cases', 'recent'], (old: unknown) => prepend(old, 5))
  qc.setQueryData(['cases', 'mine'], (old: unknown) => prepend(old, 100))
}
