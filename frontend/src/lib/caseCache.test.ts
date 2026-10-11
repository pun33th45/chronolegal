import { describe, expect, it } from 'vitest'
import { QueryClient } from '@tanstack/react-query'
import { insertNewCase, reconcileAfterMutation, recordUploadCompleted, removeCaseOptimistically, restoreSnapshot } from './caseCache'
import type { AnalyticsDashboard, CaseStats, LegalCaseSummary } from '@/types'

const judgment = (case_id: string, chunk_count: number) => ({ case_id, chunk_count, case_name: case_id }) as LegalCaseSummary

function seeded() {
  const qc = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } })
  const a = judgment('a', 120)
  const b = judgment('b', 30)
  qc.setQueryData(['knowledge-base', { page: 1 }], [a, b])
  qc.setQueryData(['knowledge-base', { page: 1, q: 'a' }], [a])
  qc.setQueryData(['knowledge-base-count', { q: undefined, court: undefined }], 2)
  qc.setQueryData(['knowledge-base-count', { q: 'zzz', court: undefined }], 0)
  qc.setQueryData(['cases', 'recent'], [b, a])
  qc.setQueryData(['cases', 'mine'], [a])
  qc.setQueryData(['analytics', 'dashboard'], { total_cases: 2, total_embeddings: 150 } as AnalyticsDashboard)
  qc.setQueryData(['case', 'a'], { case_id: 'a', full_text: 'x' })
  qc.setQueryData(['conversations'], [{ id: 'c1' }])
  return { qc, a }
}

describe('removeCaseOptimistically', () => {
  it('removes the judgment everywhere and adjusts counts by exactly what it contributed', async () => {
    const { qc, a } = seeded()
    await removeCaseOptimistically(qc, a)
    expect(qc.getQueryData(['knowledge-base', { page: 1 }])).toEqual([judgment('b', 30)])
    expect(qc.getQueryData(['knowledge-base', { page: 1, q: 'a' }])).toEqual([])
    expect(qc.getQueryData(['cases', 'recent'])).toEqual([judgment('b', 30)])
    expect(qc.getQueryData(['cases', 'mine'])).toEqual([])
    expect(qc.getQueryData(['knowledge-base-count', { q: undefined, court: undefined }])).toBe(1)
    expect(qc.getQueryData(['knowledge-base-count', { q: 'zzz', court: undefined }])).toBe(0) // filtered count untouched
    expect(qc.getQueryData<AnalyticsDashboard>(['analytics', 'dashboard'])).toMatchObject({ total_cases: 1, total_embeddings: 30 })
    expect(qc.getQueryData(['case', 'a'])).toBeUndefined()
    expect(qc.getQueryData(['conversations'])).toEqual([{ id: 'c1' }]) // unrelated cache untouched
  })

  it('rollback restores every touched entry exactly', async () => {
    const { qc, a } = seeded()
    const before = {
      list: qc.getQueryData(['knowledge-base', { page: 1 }]),
      recent: qc.getQueryData(['cases', 'recent']),
      count: qc.getQueryData(['knowledge-base-count', { q: undefined, court: undefined }]),
      stats: qc.getQueryData(['analytics', 'dashboard']),
    }
    const snap = await removeCaseOptimistically(qc, a)
    restoreSnapshot(qc, snap)
    expect(qc.getQueryData(['knowledge-base', { page: 1 }])).toEqual(before.list)
    expect(qc.getQueryData(['cases', 'recent'])).toEqual(before.recent)
    expect(qc.getQueryData(['knowledge-base-count', { q: undefined, court: undefined }])).toBe(before.count)
    expect(qc.getQueryData(['analytics', 'dashboard'])).toEqual(before.stats)
  })
})

describe('invalidation stays targeted', () => {
  it('marks judgment data stale without touching unrelated caches', () => {
    const { qc } = seeded()
    reconcileAfterMutation(qc)
    expect(qc.getQueryState(['analytics', 'dashboard'])?.isInvalidated).toBe(true)
    expect(qc.getQueryState(['cases', 'recent'])?.isInvalidated).toBe(true)
    expect(qc.getQueryState(['conversations'])?.isInvalidated).toBe(false)
  })

  it('a finished upload adds exactly one judgment and its passages, and marks lists stale', () => {
    const { qc } = seeded()
    qc.setQueryData(['search-filters'], { courts: [] })
    recordUploadCompleted(qc, 40)
    expect(qc.getQueryData<AnalyticsDashboard>(['analytics', 'dashboard'])).toMatchObject({ total_cases: 3, total_embeddings: 190 })
    expect(qc.getQueryData(['knowledge-base-count', { q: undefined, court: undefined }])).toBe(3)
    expect(qc.getQueryData(['knowledge-base-count', { q: 'zzz', court: undefined }])).toBe(0)
    for (const key of [['knowledge-base', { page: 1 }], ['analytics', 'dashboard'], ['search-filters']]) {
      expect(qc.getQueryState(key)?.isInvalidated).toBe(true)
    }
    expect(qc.getQueryState(['conversations'])?.isInvalidated).toBe(false)
  })

  it('a new judgment is put at the top of the default recent lists only, once', () => {
    const { qc } = seeded()
    const n = judgment('new', 40)
    insertNewCase(qc, n)
    insertNewCase(qc, n) // idempotent
    expect(qc.getQueryData<LegalCaseSummary[]>(['knowledge-base', { page: 1 }])?.map((c) => c.case_id)).toEqual(['new', 'a', 'b'])
    expect(qc.getQueryData<LegalCaseSummary[]>(['knowledge-base', { page: 1, q: 'a' }])?.map((c) => c.case_id)).toEqual(['a']) // filtered view untouched
    expect(qc.getQueryData<LegalCaseSummary[]>(['cases', 'recent'])?.[0].case_id).toBe('new')
    expect(qc.getQueryData<LegalCaseSummary[]>(['cases', 'mine'])?.map((c) => c.case_id)).toEqual(['new', 'a'])
  })
})

describe('dashboard corpus stats', () => {
  const stats = (total_judgments: number, total_passages: number) =>
    ({ total_judgments, courts: 1, earliest_judgment_date: null, latest_judgment_date: null, last_indexed_at: null, total_passages }) as CaseStats

  it('delete adjusts the dashboard stats exactly, and rollback restores them', async () => {
    const { qc, a } = seeded()
    qc.setQueryData(['cases', 'stats'], stats(2, 150))
    const snap = await removeCaseOptimistically(qc, a)
    expect(qc.getQueryData<CaseStats>(['cases', 'stats'])).toMatchObject({ total_judgments: 1, total_passages: 30 })
    restoreSnapshot(qc, snap)
    expect(qc.getQueryData<CaseStats>(['cases', 'stats'])).toMatchObject({ total_judgments: 2, total_passages: 150 })
  })

  it('a finished upload adds one judgment, its passages and a fresh last-indexed time', () => {
    const { qc } = seeded()
    qc.setQueryData(['cases', 'stats'], stats(2, 150))
    recordUploadCompleted(qc, 40)
    const s = qc.getQueryData<CaseStats>(['cases', 'stats'])!
    expect(s.total_judgments).toBe(3)
    expect(s.total_passages).toBe(190)
    expect(s.last_indexed_at).not.toBeNull()
    expect(qc.getQueryState(['cases', 'stats'])?.isInvalidated).toBe(true)
  })
})
