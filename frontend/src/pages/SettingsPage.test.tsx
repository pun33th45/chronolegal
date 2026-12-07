// @vitest-environment jsdom
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useAuthStore } from '@/store/authStore'

const USER = {
  id: 'u1', email: 'asha@example.com', username: 'asha', full_name: 'Asha', is_active: true,
  is_verified: true, is_admin: false, google_connected: false, created_at: '2026-01-01T00:00:00Z',
}

const changePassword = vi.fn()

vi.mock('@/services/api', () => ({
  authApi: {
    me: vi.fn(async () => USER),
    changePassword: (...a: unknown[]) => changePassword(...a),
  },
  analyticsApi: { dashboard: vi.fn(async () => ({ total_cases: 0, total_embeddings: 0 })) },
  chatApi: { getConversations: vi.fn(async () => []) },
}))
vi.mock('react-hot-toast', () => ({ default: { success: vi.fn(), error: vi.fn() } }))

beforeAll(async () => {
  await import('./SettingsPage')
}, 30_000)

afterEach(cleanup)

beforeEach(() => {
  changePassword.mockReset()
  useAuthStore.getState().setTokens('old-access', 'old-refresh', USER as never)
})

async function submit() {
  const { default: SettingsPage } = await import('./SettingsPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <SettingsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  fireEvent.change(await screen.findByLabelText('Current password'), { target: { value: 'Old-pass-1' } })
  fireEvent.change(screen.getByLabelText('New password'), { target: { value: 'New-pass-12' } })
  fireEvent.change(screen.getByLabelText('Confirm new password'), { target: { value: 'New-pass-12' } })
  fireEvent.click(screen.getByRole('button', { name: 'Update password' }))
}

describe('Change password', () => {
  it('keeps this session signed in with the fresh tokens the server returns', async () => {
    changePassword.mockResolvedValue({
      access_token: 'new-access', refresh_token: 'new-refresh', token_type: 'bearer', expires_in: 3600, user: USER,
    })
    await submit()
    await waitFor(() => expect(useAuthStore.getState().accessToken).toBe('new-access'))
    expect(changePassword).toHaveBeenCalledWith('Old-pass-1', 'New-pass-12')
    expect(useAuthStore.getState().refreshToken).toBe('new-refresh')
    expect(useAuthStore.getState().isAuthenticated).toBe(true)
  })

  it('keeps the existing tokens when the change is rejected', async () => {
    changePassword.mockRejectedValue(
      Object.assign(new Error('bad'), { isAxiosError: true, response: { status: 400, data: { detail: 'Current password is incorrect' } } }),
    )
    await submit()
    await waitFor(() => expect(changePassword).toHaveBeenCalled())
    expect(useAuthStore.getState().accessToken).toBe('old-access')
  })
})
