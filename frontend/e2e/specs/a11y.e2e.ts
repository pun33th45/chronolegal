// axe-core WCAG 2.1 A/AA scan of every main view, light and dark. Fails on serious or
// critical violations; moderate/minor ones are attached to the report.
import { test, expect, type Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { THEMES, caseId, newContext, openEvents, openSavedAnswer } from './fixtures'

test.skip(({ browserName }) => browserName !== 'chromium', 'axe rules do not depend on the engine; run once')

type View = { name: string; auth?: boolean; open: (page: Page) => Promise<void> }

const VIEWS: View[] = [
  { name: 'landing', auth: false, open: async (p) => { await p.goto('/'); await p.getByRole('heading', { level: 1 }).waitFor() } },
  { name: 'dashboard', open: async (p) => { await p.goto('/dashboard'); await p.getByRole('heading', { level: 1 }).waitFor() } },
  { name: 'chat answer', open: async (p) => openSavedAnswer(p, 'temporal') },
  {
    name: 'chat evidence panel',
    open: async (p) => {
      await openSavedAnswer(p, 'temporal')
      await p.locator('button[data-citation]').first().click()
      await p.getByRole('complementary', { name: 'Evidence panel' }).waitFor()
    },
  },
  { name: 'events timeline', open: async (p) => { await openEvents(p, 'Rudul Sah', 'timeline'); await p.getByTestId('timeline-view').waitFor() } },
  { name: 'events graph', open: async (p) => { await openEvents(p, 'Rudul Sah', 'graph'); await p.getByRole('group', { name: /^Relation graph/ }).waitFor() } },
  { name: 'events table', open: async (p) => { await openEvents(p, 'Rudul Sah', 'table'); await p.getByTestId('event-table').waitFor() } },
  {
    name: 'event drawer',
    open: async (p) => {
      await openEvents(p, 'Rudul Sah', 'table')
      await p.getByTestId('event-table').getByRole('row').nth(2).click()
      await p.getByTestId('event-inspector').waitFor()
    },
  },
  { name: 'library', open: async (p) => { await p.goto('/knowledge-base'); await p.getByText(/Rudul Sah/).first().waitFor() } },
  { name: 'search', open: async (p) => { await p.goto('/search?q=compensation+for+illegal+detention'); await p.locator('article').first().waitFor({ timeout: 60_000 }) } },
  {
    name: 'compare (details, no LLM call)',
    open: async (p) => {
      await p.goto('/dashboard')
      const [a, b] = [await caseId(p, 'Rudul Sah'), await caseId(p, 'D.K. Basu')]
      await p.goto('/compare')
      await p.getByLabel('Case A', { exact: true }).selectOption(a)
      await p.getByLabel('Case B', { exact: true }).selectOption(b)
      await p.getByRole('table').first().waitFor()
    },
  },
  // Scan once every chart has loaded: while skeletons show, <main> scrolls with nothing
  // focusable inside and axe flags scrollable-region-focusable (seen 1 in 6 runs).
  { name: 'analytics', open: async (p) => { await p.goto('/analytics'); await p.getByRole('heading', { level: 1 }).waitFor(); await p.locator('svg[aria-label="Judgment and provision network"]').waitFor(); await expect(p.locator('main [aria-busy="true"]')).toHaveCount(0, { timeout: 30_000 }); await p.waitForTimeout(500) } },
  {
    name: 'command palette',
    open: async (p) => {
      await p.goto('/dashboard')
      await p.getByRole('heading', { level: 1 }).waitFor()
      await p.keyboard.press('Control+k')
      await p.getByRole('combobox').fill('Rudul')
      await p.getByRole('option').first().waitFor()
    },
  },
]

for (const theme of THEMES) {
  for (const view of VIEWS) {
    test(`axe: ${view.name} (${theme})`, async ({ browser }, info) => {
      const ctx = await newContext(browser, { theme, auth: view.auth !== false })
      const page = await ctx.newPage()
      await view.open(page)
      await page.waitForTimeout(500)
      const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
      const blocking = results.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')
      const summary = results.violations.map((v) => ({
        id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.slice(0, 5).map((n) => `${n.target.join(' ')} — ${n.failureSummary?.split('\n')[1] ?? ''}`),
      }))
      await info.attach('axe-violations.json', { body: JSON.stringify(summary, null, 2), contentType: 'application/json' })
      await ctx.close()
      expect(blocking.map((v) => `${v.id} (${v.impact}): ${v.help}\n  ${v.nodes.slice(0, 5).map((n) => n.target.join(' ')).join('\n  ')}`)).toEqual([])
    })
  }
}
