// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { loginPathFor, rememberNext, safeNext, takeRememberedNext } from './returnTo'

describe('returnTo', () => {
  it('accepts same-site paths, with or without encoding', () => {
    expect(safeNext('/compare?a=1&b=2')).toBe('/compare?a=1&b=2')
    expect(safeNext(encodeURIComponent('/cases/abc'))).toBe('/cases/abc')
  })

  it('rejects anything that could leave the site or loop back to auth', () => {
    for (const bad of ['//evil.com', 'https://evil.com', 'evil.com', String.raw`/\evil.com`,'/login', '/register?x=1', '/auth/google/callback', '/a\nb', '%E0%A4%A', null, '']) {
      expect(safeNext(bad as string | null)).toBeNull()
    }
  })

  it('builds the login URL for a protected page', () => {
    expect(loginPathFor('/compare?a=1')).toBe('/login?next=%2Fcompare%3Fa%3D1')
    expect(loginPathFor('/dashboard')).toBe('/login')
    expect(loginPathFor('//evil.com')).toBe('/login')
  })

  it('remembers the page across the Google redirect, once', () => {
    rememberNext('/chat/42')
    expect(takeRememberedNext()).toBe('/chat/42')
    expect(takeRememberedNext()).toBeNull()
    rememberNext('//evil.com')
    expect(takeRememberedNext()).toBeNull()
  })
})
