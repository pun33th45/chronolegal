// Narrow layouts (390 px phone, 768 px tablet), every browser: no view scrolls the page
// sideways (wide tables and the timeline scroll inside their own boxes), the chat's
// evidence bottom sheet fits the screen and closes, and the timeline controls stay on
// screen.
import { test, expect, type Page } from '@playwright/test'
import { caseId, horizontalOverflow, newContext, openEvents, openSavedAnswer } from './fixtures'

const WIDTHS = [390, 768] as const

/** Elements that stick out past the right edge without a scrolling ancestor to contain them. */
async function offenders(page: Page) {
  return page.evaluate(() => {
    const w = document.documentElement.clientWidth
    const scrolls = (el: Element | null): boolean => {
      for (let n = el?.parentElement; n && n !== document.body; n = n.parentElement) {
        const o = getComputedStyle(n).overflowX
        if (o === 'auto' || o === 'scroll' || o === 'hidden' || o === 'clip') return true
      }
      return false
    }
    return Array.from(document.querySelectorAll('body *'))
      .filter((el) => {
        const r = el.getBoundingClientRect()
        return r.width > 0 && r.right > w + 1 && !scrolls(el)
      })
      .slice(0, 5)
      .map((el) => `${el.tagName.toLowerCase()}.${String(el.className).slice(0, 60)} right=${Math.round(el.getBoundingClientRect().right)}`)
  })
}

async function noSidewaysScroll(page: Page, label: string, issues: string[]) {
  await page.waitForTimeout(400)
  const o = await horizontalOverflow(page)
  if (o.page > 1 || o.main > 1) issues.push(`${label}: page overflows by ${o.page}px, main by ${o.main}px; ${(await offenders(page)).join('; ')}`)
}

for (const width of WIDTHS) {
  test(`layout at ${width}px`, async ({ browser, browserName }, info) => {
    test.setTimeout(240_000)
    const ctx = await newContext(browser, { width, height: width < 500 ? 844 : 1024 })
    const page = await ctx.newPage()
    const issues: string[] = []

    await page.goto('/dashboard')
    await page.getByRole('heading', { level: 1 }).waitFor()
    await noSidewaysScroll(page, 'dashboard', issues)
    const [rudul, basu] = [await caseId(page, 'Rudul Sah'), await caseId(page, 'D.K. Basu')]

    for (const key of ['temporal', 'factual'] as const) {
      await openSavedAnswer(page, key)
      await noSidewaysScroll(page, `chat (${key} answer)`, issues)
    }

    // Evidence: a bottom sheet below the desktop breakpoint.
    await page.locator('button[data-citation]').first().click()
    const sheet = page.getByRole('dialog', { name: 'Evidence' })
    await expect(sheet).toBeVisible()
    await page.waitForTimeout(400) // slide-in
    const box = (await sheet.boundingBox())!
    if (box.x < -1 || box.x + box.width > width + 1) issues.push(`evidence sheet spans x=${box.x}..${box.x + box.width} on a ${width}px screen`)
    if (box.y + box.height > (width < 500 ? 844 : 1024) + 1) issues.push('evidence sheet runs below the screen')
    await expect(sheet.getByTestId('evidence-panel')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(sheet).toBeHidden()

    // Timeline: controls on screen, plot scrolls in its own box.
    await openEvents(page, 'Rudul Sah', 'timeline')
    await page.getByTestId('timeline-view').waitFor()
    const zoom = page.getByRole('group', { name: 'Zoom' })
    if (await zoom.count()) {
      const z = (await zoom.boundingBox())!
      if (z.x < 0 || z.x + z.width > width + 1) issues.push(`timeline zoom controls at x=${z.x}..${z.x + z.width}`)
    }
    const views = page.getByRole('radiogroup').or(page.getByRole('tablist')).first()
    if (await views.count()) {
      const v = (await views.boundingBox())!
      if (v.x + v.width > width + 1) issues.push(`events view switch ends at x=${v.x + v.width}`)
    }
    await noSidewaysScroll(page, 'events timeline', issues)
    await page.goto(`/cases/${rudul}?tab=events&view=table`)
    await page.getByTestId('event-table').waitFor()
    await noSidewaysScroll(page, 'events table', issues)
    await page.goto(`/cases/${rudul}?tab=events&view=graph`)
    await page.getByRole('group', { name: /^Relation graph/ }).waitFor()
    await noSidewaysScroll(page, 'events graph', issues)

    await page.goto('/knowledge-base')
    await page.getByText(/Rudul Sah/).first().waitFor()
    await noSidewaysScroll(page, 'library', issues)
    await page.goto('/search?q=compensation+for+illegal+detention')
    await page.locator('article').first().waitFor({ timeout: 60_000 })
    await noSidewaysScroll(page, 'search', issues)
    await page.goto('/compare')
    await page.getByLabel('Case A', { exact: true }).selectOption(rudul)
    await page.getByLabel('Case B', { exact: true }).selectOption(basu)
    await page.getByRole('table').first().waitFor()
    await noSidewaysScroll(page, 'compare (details)', issues)
    await page.goto('/analytics')
    await page.getByRole('heading', { level: 1 }).waitFor()
    await page.waitForTimeout(1500)
    await noSidewaysScroll(page, 'analytics', issues)

    await ctx.close()
    await info.attach('layout-issues.txt', { body: issues.join('\n') || 'none', contentType: 'text/plain' })
    console.log(`[${browserName} ${width}px] ${issues.length ? issues.join('\n  ') : 'no issues'}`)
    expect(issues).toEqual([])
  })
}
