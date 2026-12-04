// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

afterEach(cleanup)

const api = vi.hoisted(() => ({ stats: vi.fn(), reindex: vi.fn() }))
vi.mock('@/services/api', () => ({ adminApi: { stats: api.stats, reindex: api.reindex } }))

async function renderAdmin() {
  const { default: AdminPage } = await import('./AdminPage')
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AdminPage />
    </QueryClientProvider>,
  )
}

describe('AdminPage when stats cannot be loaded', () => {
  it('tells a non-administrator so, without live admin controls (and does not retry a 403)', async () => {
    api.stats.mockReset().mockRejectedValue({ response: { status: 403, data: { detail: 'Admin access required' } } })
    await renderAdmin()
    expect(await screen.findByText('Administrator access required')).toBeTruthy()
    expect(screen.queryByText('Re-index All')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Try Again' })).toBeNull()
    expect(api.stats).toHaveBeenCalledTimes(1)
  }, 15_000)

  it('offers a retry for other failures', async () => {
    api.stats.mockReset().mockRejectedValue({ response: { status: 500 } })
    await renderAdmin()
    expect(await screen.findByText('Could not load admin statistics', undefined, { timeout: 10_000 })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Try Again' })).toBeTruthy()
  }, 20_000)
})
