// @vitest-environment jsdom
// Upload page: the "What happens to your judgment" stepper follows the
// backend's real stage (never a faked step), events are described but never
// shown as running, and this account's recent uploads list their status.
// API mocked; nothing is uploaded.
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { UploadStatus } from '@/services/api'

const api = vi.hoisted(() => ({ upload: vi.fn(), status: vi.fn(), estimate: vi.fn(), list: vi.fn(), get: vi.fn() }))
vi.mock('@/services/api', () => ({
  documentsApi: { upload: api.upload, status: api.status, estimate: api.estimate },
  casesApi: { list: api.list, get: api.get },
}))

const mine = (case_id: string, case_name: string, is_embedded: boolean) => ({
  id: case_id, case_id, case_name, court: 'Supreme Court of India', judges: [], judgment_date: '1996-12-18', acts: null,
  decision_type: null, summary: null, citation_count: 0, chunk_count: 41, is_embedded, source_file: null,
  created_at: new Date().toISOString(),
})

beforeAll(async () => {
  await import('./UploadPage')
}, 30_000)
beforeEach(() => {
  api.upload.mockReset().mockResolvedValue({ task_id: 't1', message: 'accepted' })
  api.status.mockReset()
  api.estimate.mockReset().mockResolvedValue({ estimated_seconds: 40, estimate_confidence: 'medium' })
  api.list.mockReset().mockResolvedValue([mine('a', 'D.K. Basu v. State of West Bengal', true), mine('b', 'Draft order', false)])
  api.get.mockReset()
})
afterEach(cleanup)

async function renderPage() {
  const { default: UploadPage } = await import('./UploadPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/upload']}>
        <UploadPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const steps = () =>
  within(screen.getByRole('region', { name: 'What happens to your judgment' }))
    .getAllByRole('listitem')
    .map((li) => li.querySelector('p')?.textContent)

describe('stepState', () => {
  it('groups the real stages: done, in progress, failed, idle', async () => {
    const { stepState } = await import('./UploadPage')
    const s = (status: UploadStatus['status'], extra: Partial<UploadStatus> = {}) => ({ status, filename: 'x.pdf', ...extra })
    expect(stepState(['extracting'], null)).toBe('idle')
    expect(stepState(['extracting'], s('queued'))).toBe('pending')
    expect(stepState(['chunking', 'extracting_entities'], s('extracting_entities'))).toBe('active')
    expect(stepState(['extracting'], s('extracting_entities'))).toBe('done')
    expect(stepState(['embedding', 'indexing'], s('chunking'))).toBe('pending')
    expect(stepState(['embedding', 'indexing'], s('failed', { failed_stage: 'indexing' }))).toBe('failed')
    expect(stepState(['embedding', 'indexing'], s('done'))).toBe('done')
  })
})

describe('Upload page', () => {
  it('before an upload: four steps, events described as built later', async () => {
    await renderPage()
    expect(steps()).toEqual(['Extract', 'Understand', 'Index', 'Events'])
    expect(screen.getByText(/extracted the first time you open the judgment’s Events tab, not during upload/)).toBeTruthy()
  })

  it('while processing, the stepper follows the backend stage', async () => {
    api.status.mockResolvedValue({ status: 'embedding', filename: 'basu.pdf', chunks: 10, embedded_chunks: 4 })
    await renderPage()
    const input = document.getElementById('judgment-file') as HTMLInputElement
    fireEvent.change(input, { target: { files: [new File(['judgment text'], 'basu.pdf', { type: 'application/pdf' })] } })
    fireEvent.click(screen.getByRole('button', { name: /Process Judgment/ }))
    expect(await screen.findByText(/Creating semantic embeddings/)).toBeTruthy()
    expect(steps()).toEqual(['Extract (done)', 'Understand (done)', 'Index (in progress)', 'Events'])
    expect(screen.getByRole('progressbar', { name: 'Passages embedded' }).getAttribute('aria-valuenow')).toBe('4')
  })

  it('lists this account’s recent uploads with their status', async () => {
    await renderPage()
    const list = within(await screen.findByRole('region', { name: 'Your recent uploads' }))
    expect(await list.findByRole('link', { name: 'D.K. Basu v. State of West Bengal' })).toBeTruthy()
    expect(list.getByText('Indexed')).toBeTruthy()
    expect(list.getByText('Not indexed')).toBeTruthy()
    expect(api.list).toHaveBeenCalledWith({ mine: true, page_size: 100, sort_by: 'recent' })
  })
})
