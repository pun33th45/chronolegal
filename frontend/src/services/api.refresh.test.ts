// @vitest-environment jsdom
// Refresh tokens are rotated by the backend (the old one is revoked on first
// use), so concurrent 401s must share one /auth/refresh call. Before this,
// four parallel requests sent four refreshes with the same token; three were
// rejected and the user was logged out (reproduced in the browser).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import axios, { AxiosError, type InternalAxiosRequestConfig } from 'axios'
import api, { refreshSession } from './api'
import { useAuthStore } from '@/store/authStore'

const USER = { id: 'u1', email: 'qa@example.com', username: 'qa', full_name: 'QA', is_active: true, is_admin: false, created_at: '2026-12-03' }
const originalAdapter = api.defaults.adapter

beforeEach(() => {
  useAuthStore.setState({ accessToken: 'expired', refreshToken: 'refresh-1', user: USER as never, isAuthenticated: true })
})
afterEach(() => {
  vi.restoreAllMocks()
  api.defaults.adapter = originalAdapter
})

const refreshed = { data: { access_token: 'fresh', refresh_token: 'refresh-2', user: USER } }

describe('refreshSession', () => {
  it('shares one refresh between concurrent callers', async () => {
    const post = vi.spyOn(axios, 'post').mockResolvedValue(refreshed)
    const tokens = await Promise.all([refreshSession(), refreshSession(), refreshSession()])
    expect(tokens).toEqual(['fresh', 'fresh', 'fresh'])
    expect(post).toHaveBeenCalledTimes(1)
    expect(post.mock.calls[0][1]).toEqual({ refresh_token: 'refresh-1' })
    expect(useAuthStore.getState()).toMatchObject({ accessToken: 'fresh', refreshToken: 'refresh-2', isAuthenticated: true })
  })

  it('logs out once when the session cannot be renewed', async () => {
    vi.spyOn(axios, 'post').mockRejectedValue(new Error('401'))
    expect(await Promise.all([refreshSession(), refreshSession()])).toEqual([null, null])
    expect(useAuthStore.getState().isAuthenticated).toBe(false)
  })

  const httpError = (status: number) =>
    new AxiosError('refresh failed', 'ERR_BAD_RESPONSE', undefined, undefined, {
      status, statusText: '', data: {}, headers: {}, config: {} as InternalAxiosRequestConfig,
    })

  it('keeps the session when the session store is briefly unavailable (503)', async () => {
    vi.spyOn(axios, 'post').mockRejectedValue(httpError(503))
    expect(await refreshSession()).toBeNull()
    expect(useAuthStore.getState()).toMatchObject({ refreshToken: 'refresh-1', isAuthenticated: true })
  })

  it('logs out when the refresh token is rejected (401)', async () => {
    vi.spyOn(axios, 'post').mockRejectedValue(httpError(401))
    expect(await refreshSession()).toBeNull()
    expect(useAuthStore.getState().isAuthenticated).toBe(false)
  })

  // What another tab leaves in the shared saved session after it refreshed.
  const anotherTabRefreshed = () =>
    localStorage.setItem('chronolegal-auth', JSON.stringify({
      state: { accessToken: 'fresh-other-tab', refreshToken: 'refresh-other-tab', user: USER, isAuthenticated: true },
      version: 0,
    }))

  it('uses the newest saved refresh token, not this tab\'s stale copy', async () => {
    anotherTabRefreshed() // this tab still holds refresh-1 in memory
    expect(useAuthStore.getState().refreshToken).toBe('refresh-1')
    const post = vi.spyOn(axios, 'post').mockResolvedValue(refreshed)
    await refreshSession()
    expect(post.mock.calls[0][1]).toEqual({ refresh_token: 'refresh-other-tab' })
  })

  it('adopts the tokens of a tab that rotated first instead of signing out', async () => {
    vi.spyOn(axios, 'post').mockImplementation(async () => {
      anotherTabRefreshed() // the other tab won the race for refresh-1
      throw httpError(401)
    })
    expect(await refreshSession()).toBe('fresh-other-tab')
    expect(useAuthStore.getState()).toMatchObject({ refreshToken: 'refresh-other-tab', isAuthenticated: true })
  })

  it('starts a new refresh after the previous one has finished', async () => {
    const post = vi.spyOn(axios, 'post').mockResolvedValue(refreshed)
    await refreshSession()
    await refreshSession()
    expect(post).toHaveBeenCalledTimes(2)
  })
})

describe('401 interceptor', () => {
  it('retries every parallel request after a single refresh', async () => {
    const post = vi.spyOn(axios, 'post').mockResolvedValue(refreshed)
    api.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      const auth = String(config.headers?.Authorization ?? '')
      if (auth !== 'Bearer fresh') {
        const response = { status: 401, statusText: 'Unauthorized', data: { detail: 'expired' }, headers: {}, config }
        throw new AxiosError('401', 'ERR_BAD_REQUEST', config, null, response)
      }
      return { status: 200, statusText: 'OK', data: { url: config.url }, headers: {}, config }
    }
    const results = await Promise.all(['/a', '/b', '/c', '/d'].map((u) => api.get(u).then((r) => r.data.url)))
    expect(results).toEqual(['/a', '/b', '/c', '/d'])
    expect(post).toHaveBeenCalledTimes(1)
    expect(useAuthStore.getState().isAuthenticated).toBe(true)
  })
})
