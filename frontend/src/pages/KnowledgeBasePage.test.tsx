// @vitest-environment jsdom
// Delete on library cards follows one rule — the server's per-user can_delete
// flag (uploader or administrator), the same rule DELETE /cases/{id} enforces.
// Mocked records only; nothing is deleted.
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient } from '@tanstack/react-query'
import { create } from 'zustand'
import type { LegalCaseSummary } from '@/types'
import { JudgmentCard } from './KnowledgeBasePage'
import { canDeleteJudgment, DELETE_POLICY } from '@/lib/casePermissions'
import { clearCacheOnUserChange } from '@/lib/sessionCache'

afterEach(cleanup)

const PUNEETH = 'd3342a2c-a3b4-42c1-92e0-f5c90352da8e'
const DEMO = 'c27d8f9d-0000-4000-8000-000000000000'
const judgment = (case_id: string, case_name: string, extra: Partial<LegalCaseSummary> = {}): LegalCaseSummary => ({
  id: case_id, case_id, case_name, court: 'Supreme Court of India', judges: ['A', 'B'], judgment_date: '1996-12-18', acts: null,
  decision_type: null, summary: null, citation_count: 0, chunk_count: 50, is_embedded: true, source_file: 'judgment.pdf',
  created_at: '2026-10-01T00:00:00Z', ...extra,
})
// The five judgments in the library: four uploaded by one account, R.C. Poudyal by another.
const LIBRARY = [
  judgment(`upload_${PUNEETH}_631c2d20`, 'Rudul Sah v. State of Bihar and Another'),
  judgment(`upload_${PUNEETH}_9a419de9`, 'Prakash Singh v. Union of India'),
  judgment(`upload_${DEMO}_6b976662`, 'R.C. Poudyal and Anr. Etc. Etc. v. Union of India and Ors. Etc. Etc.'),
  judgment(`upload_${PUNEETH}_dde485b2`, 'Arnesh Kumar v. State of Bihar'),
  judgment(`upload_${PUNEETH}_7ae65c23`, 'D.K. Basu v. State of West Bengal'),
]
/** What the server sends for a viewer: can_delete = uploader or admin. */
const asSeenBy = (viewer: string, admin = false) =>
  LIBRARY.map((c) => ({ ...c, can_delete: admin || c.case_id.startsWith(`upload_${viewer}_`) }))

function renderCards(cards: LegalCaseSummary[], onDelete = vi.fn()) {
  render(
    <MemoryRouter>
      {cards.map((c) => <div key={c.case_id} data-testid={c.case_id}><JudgmentCard caseData={c} onDelete={() => onDelete(c.case_id)} /></div>)}
    </MemoryRouter>,
  )
  return onDelete
}

/** Compare, Passages and Delete live in each card's "More actions" menu (opened by keyboard). */
function openMenu(caseId: string) {
  fireEvent.keyDown(within(screen.getByTestId(caseId)).getByRole('button', { name: /^More actions for/ }), { key: 'Enter' })
  return screen.getByRole('menu')
}
function closeMenu() {
  fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' })
}
function deleteItem(caseId: string) {
  return within(openMenu(caseId)).getByRole('menuitem', { name: /^Delete judgment/ })
}
const isDisabled = (el: HTMLElement) => el.getAttribute('aria-disabled') === 'true'

describe('Delete on library cards', () => {
  it.each([
    ['the uploader of four judgments', asSeenBy(PUNEETH), [true, true, false, true, true]],
    ['the uploader of R.C. Poudyal only (the reported screen)', asSeenBy(DEMO), [false, false, true, false, false]],
    ['an administrator', asSeenBy('anyone', true), [true, true, true, true, true]],
    ['a user who uploaded none of them', asSeenBy('0a2b96ad-0000-4000-8000-000000000000'), [false, false, false, false, false]],
  ])('every card shows Delete, enabled exactly where %s may delete', (_who, cards, allowed) => {
    const onDelete = renderCards(cards)
    cards.forEach((c, i) => {
      const item = deleteItem(c.case_id)
      expect(isDisabled(item)).toBe(!allowed[i])
      fireEvent.click(item)
      if (screen.queryByRole('menu')) closeMenu() // a disabled item leaves the menu open
    })
    expect(onDelete.mock.calls.map((x) => x[0])).toEqual(cards.filter((_, i) => allowed[i]).map((c) => c.case_id))
  })

  it('a disallowed Delete explains why, visibly, inside the menu', () => {
    renderCards(asSeenBy(DEMO))
    const item = deleteItem(LIBRARY[0].case_id)
    expect(item.getAttribute('aria-label')).toMatch(/not allowed/)
    expect(item.textContent).toContain(DELETE_POLICY)
    expect(document.getElementById(item.getAttribute('aria-describedby')!)?.textContent).toBe(DELETE_POLICY)
  })

  it('missing optional metadata never changes the decision', () => {
    const bare = { court: null, judges: null, judgment_date: null, source_file: null, summary: null, acts: null }
    const cards = [
      judgment(`upload_${PUNEETH}_bare0001`, 'Owned, no metadata', { ...bare, can_delete: true }),
      judgment(`upload_${DEMO}_bare0002`, 'Not owned, no metadata', { ...bare, can_delete: false }),
      judgment('seeded-case', 'Flag missing entirely', bare), // no can_delete at all
    ]
    renderCards(cards)
    const expected = [false, true, true] // absent flag = not allowed
    cards.forEach((c, i) => {
      expect(isDisabled(deleteItem(c.case_id))).toBe(expected[i])
      closeMenu()
    })
    // The other actions are unchanged on every card: two visible, two in the menu.
    for (const c of cards) {
      const card = within(screen.getByTestId(c.case_id))
      for (const name of [/^Open$/, /Research/]) expect(card.getByRole('button', { name })).toBeTruthy()
      const menu = within(openMenu(c.case_id))
      for (const name of [/^Compare/, /passages/i]) expect(menu.getByRole('menuitem', { name })).toBeTruthy()
      closeMenu()
    }
  })

  it('canDeleteJudgment trusts only an explicit true', () => {
    expect(canDeleteJudgment({ can_delete: true })).toBe(true)
    expect(canDeleteJudgment({ can_delete: false })).toBe(false)
    expect(canDeleteJudgment({})).toBe(false)
  })
})

describe('cached data does not outlive the signed-in user', () => {
  it('clears every cached query when the user changes, not on token refresh', () => {
    const store = create<{ user: { id: string } | null; accessToken: string | null }>(() => ({ user: { id: 'demo' }, accessToken: 't1' }))
    const qc = new QueryClient()
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const stop = clearCacheOnUserChange(qc, store as any)
    qc.setQueryData(['knowledge-base', {}], asSeenBy(DEMO))
    store.setState({ accessToken: 't2' }) // same user, refreshed token: keep the cache
    expect(qc.getQueryData(['knowledge-base', {}])).toBeTruthy()
    store.setState({ user: { id: 'puneeth' }, accessToken: 't3' }) // another account in the same tab
    expect(qc.getQueryData(['knowledge-base', {}])).toBeUndefined()
    qc.setQueryData(['conversations'], [{ id: 'c1' }])
    store.setState({ user: null, accessToken: null }) // sign-out
    expect(qc.getQueryData(['conversations'])).toBeUndefined()
    stop()
  })
})
