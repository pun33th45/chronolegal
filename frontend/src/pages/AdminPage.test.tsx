// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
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

describe('AdminPage with statistics', () => {
  const STATS = {
    total_cases: 7, embedded_cases: 6, pending_embedding: 1, total_chunks: 523, chroma_collection_count: 523,
    total_users: 4, active_users_today: 0, total_searches_today: 31, avg_latency_ms: 812.4, cache_hit_rate: 0, storage_used_mb: 0,
  }

  it('groups the real figures and leaves out the fixed zeros', async () => {
    api.stats.mockReset().mockResolvedValue(STATS)
    await renderAdmin()
    for (const group of ['Corpus', 'Usage', 'Performance']) expect(await screen.findByRole('heading', { name: group })).toBeTruthy()
    expect(screen.getByText('Pending indexing')).toBeTruthy()
    expect(screen.getByText('812 ms')).toBeTruthy()
    expect(screen.getByText('All time (no daily count yet)')).toBeTruthy()
    expect(screen.queryByText(/cache/i)).toBeNull()
    expect(screen.queryByText(/storage/i)).toBeNull()
  })

  it('Re-index All asks first, says what it does, and only then starts', async () => {
    api.stats.mockReset().mockResolvedValue(STATS)
    api.reindex.mockReset().mockResolvedValue({ task_id: 't', message: 'started' })
    await renderAdmin()
    fireEvent.click(await screen.findByRole('button', { name: 'Re-index All' }))
    const dialog = await screen.findByRole('dialog', { name: 'Index pending judgments?' })
    expect(within(dialog).getByText(/1 judgment will be embedded/)).toBeTruthy()
    expect(api.reindex).not.toHaveBeenCalled()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Start indexing' }))
    await waitFor(() => expect(api.reindex).toHaveBeenCalledTimes(1))
  })

  it('with nothing pending, indexing cannot be started', async () => {
    api.stats.mockReset().mockResolvedValue({ ...STATS, embedded_cases: 7, pending_embedding: 0 })
    await renderAdmin()
    fireEvent.click(await screen.findByRole('button', { name: 'Re-index All' }))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText(/nothing to index/)).toBeTruthy()
    expect((within(dialog).getByRole('button', { name: 'Start indexing' }) as HTMLButtonElement).disabled).toBe(true)
  })
})
