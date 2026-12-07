// Shared helpers for the e2e specs. Real backend, real data; the session and the saved
// conversation links come from files OUTSIDE the repository (see e2e/test-account.mjs and
// e2e/screenshots.mjs, which writes CONV_FILE).
import { readFileSync } from 'node:fs'
import { expect, type Browser, type BrowserContext, type Page } from '@playwright/test'

export const AUTH_STATE = process.env.AUTH_STATE ?? ''
export const CONV_FILE = process.env.CONV_FILE ?? ''
export const requireEnv = () => {
  if (!AUTH_STATE || !CONV_FILE) throw new Error('Set AUTH_STATE and CONV_FILE (both outside the repository).')
}

export type Theme = 'light' | 'dark'
export const THEMES: Theme[] = ['light', 'dark']

export async function newContext(
  browser: Browser,
  { theme = 'light', auth = true, width = 1440, height = 900, reducedMotion = 'reduce', forcedColors }: {
    theme?: Theme; auth?: boolean; width?: number; height?: number
    reducedMotion?: 'reduce' | 'no-preference'; forcedColors?: 'active' | 'none'
  } = {},
): Promise<BrowserContext> {
  requireEnv()
  const ctx = await browser.newContext({
    viewport: { width, height },
    colorScheme: theme,
    reducedMotion,
    ...(forcedColors ? { forcedColors } : {}),
    ...(auth ? { storageState: AUTH_STATE } : {}),
  })
  await ctx.addInitScript((t) => localStorage.setItem('chronolegal-theme', t), theme)
  return ctx
}

/** Saved conversation paths (path + query: the case scope lives in the URL). */
export function conversations(): Record<'factual' | 'temporal' | 'unanswerable', string> {
  requireEnv()
  return JSON.parse(readFileSync(CONV_FILE, 'utf8'))
}

/** Case id by (part of) its name, through the same API the app uses. */
export async function caseId(page: Page, name: string): Promise<string> {
  const id = await page.evaluate(async (n) => {
    const raw = localStorage.getItem('chronolegal-auth')
    const token = raw ? JSON.parse(raw).state?.accessToken : null
    const r = await fetch('/api/v1/cases/?page_size=100', { headers: token ? { Authorization: `Bearer ${token}` } : {} })
    if (!r.ok) return null
    const cases: { case_id: string; case_name: string }[] = await r.json()
    return cases.find((c) => c.case_name.includes(n))?.case_id ?? null
  }, name)
  expect(id, `case "${name}" visible to the test account`).toBeTruthy()
  return id!
}

/** Open a saved answer and wait until it has rendered (its Copy action is shown). */
export async function openSavedAnswer(page: Page, key: 'factual' | 'temporal' | 'unanswerable') {
  await page.goto(conversations()[key])
  await page.getByRole('button', { name: /^Copy$/ }).first().waitFor({ timeout: 60_000 })
}

export async function openEvents(page: Page, name = 'Rudul Sah', view: 'timeline' | 'graph' | 'table' = 'timeline') {
  // Rudul Sah's timeline is already extracted and cached: opening it does not re-extract.
  await page.goto('/dashboard')
  const id = await caseId(page, name)
  await page.goto(`/cases/${id}?tab=events${view === 'timeline' ? '' : `&view=${view}`}`)
  await page.getByRole('heading', { name: 'What happened, and when' }).waitFor({ timeout: 60_000 })
  return id
}

/** Horizontal overflow of the page and of the scrolling <main>, in CSS px (0 = none). */
export async function horizontalOverflow(page: Page) {
  return page.evaluate(() => {
    const doc = document.documentElement
    const main = document.querySelector('main')
    return {
      page: Math.max(0, doc.scrollWidth - doc.clientWidth),
      main: main ? Math.max(0, main.scrollWidth - main.clientWidth) : 0,
    }
  })
}
