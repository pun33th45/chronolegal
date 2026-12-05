// Forced colors (Windows High Contrast) and reduced motion, emulated in Chromium (the
// only engine Playwright can force colours in). Checks that what carries meaning stays
// visible when the browser replaces the page's colours: focus indicators, SVG text and
// marks in the timeline / graph / charts, and the answer's claim markers. Screenshots of
// each view are attached for a human look.
import { test, expect, type Page } from '@playwright/test'
import { newContext, openEvents, openSavedAnswer, type Theme } from './fixtures'

test.skip(({ browserName }) => browserName !== 'chromium', 'forced-colors emulation is Chromium-only in Playwright')

/** In the page: SVG text / marks whose own colour is too close to the forced canvas behind them. */
async function invisibleSvg(page: Page, scope: string) {
  return page.evaluate((scope) => {
    type C = [number, number, number]
    const parse = (s: string): C | null => {
      const m = s.match(/rgba?\(([^)]+)\)/)
      if (!m) return null
      const p = m[1].split(/[\s,/]+/).filter(Boolean).map(Number)
      if (p.length > 3 && p[3] === 0) return null
      return [p[0], p[1], p[2]]
    }
    const lum = (c: C) => {
      const ch = c.map((v) => {
        const s = v / 255
        return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
      })
      return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]
    }
    const ratio = (a: C, b: C) => {
      const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p)
      return (x + 0.05) / (y + 0.05)
    }
    const canvas = parse(getComputedStyle(document.body).backgroundColor) ?? [255, 255, 255]
    const bad: string[] = []
    const root = document.querySelector(scope)
    if (!root) return [`${scope} not found`]
    for (const el of Array.from(root.querySelectorAll('text, circle, rect, path, line'))) {
      const r = el.getBoundingClientRect()
      if (r.width === 0 && r.height === 0) continue
      const cs = getComputedStyle(el)
      if (cs.opacity === '0' || cs.visibility === 'hidden') continue
      const isText = el.tagName === 'text'
      const fill = parse(cs.fill)
      const stroke = parseFloat(cs.strokeWidth) > 0 ? parse(cs.stroke) : null
      const best = Math.max(fill ? ratio(fill, canvas) : 0, stroke ? ratio(stroke, canvas) : 0)
      if (!fill && !stroke) continue
      // Text needs 4.5:1; a mark needs 3:1 (shapes with no fill and no stroke are hit areas).
      if (best < (isText ? 4.5 : 3)) bad.push(`${el.tagName}${isText ? ` "${el.textContent?.slice(0, 24)}"` : ''} ${best.toFixed(2)}`)
    }
    return Array.from(new Set(bad)).slice(0, 8)
  }, scope)
}

for (const theme of ['light', 'dark'] as Theme[]) {
  test(`forced colors (${theme} system scheme)`, async ({ browser }, info) => {
    test.setTimeout(180_000)
    const ctx = await newContext(browser, { theme, forcedColors: 'active' })
    const page = await ctx.newPage()
    const issues: string[] = []
    const shot = async (name: string) =>
      info.attach(`${theme}-${name}.png`, { body: await page.screenshot({ path: info.outputPath(`${theme}-${name}.png`) }), contentType: 'image/png' })

    await page.goto('/dashboard')
    await page.getByRole('heading', { level: 1 }).waitFor()
    expect(await page.evaluate(() => matchMedia('(forced-colors: active)').matches)).toBe(true)
    // Focus indicator: a box-shadow ring is dropped in forced colours; an outline survives.
    await page.locator('body').click({ position: { x: 1, y: 1 } })
    for (let i = 0; i < 6; i++) {
      await page.keyboard.press('Tab')
      const f = await page.evaluate(() => {
        const a = document.activeElement as HTMLElement | null
        if (!a || a === document.body) return null
        const cs = getComputedStyle(a)
        const outline = cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0 && !/rgba\([^)]*,\s*0\)/.test(cs.outlineColor)
        return { name: a.getAttribute('aria-label') ?? a.textContent?.trim().slice(0, 30), outline, style: `${cs.outlineStyle} ${cs.outlineWidth} ${cs.outlineColor}` }
      })
      if (f && !f.outline) issues.push(`focus indicator invisible on "${f.name}" (${f.style})`)
    }
    await shot('dashboard-focus')

    await openSavedAnswer(page, 'temporal')
    await shot('chat-answer')
    const markers = page.locator('button[aria-label^="Claim "]')
    if (await markers.count()) {
      const m = await markers.first().evaluate((el) => {
        const cs = getComputedStyle(el)
        const r = el.getBoundingClientRect()
        return { w: r.width, h: r.height, border: cs.borderTopStyle !== 'none' && parseFloat(cs.borderTopWidth) > 0, text: (el.textContent ?? '').trim(), svg: !!el.querySelector('svg') }
      })
      if (!m.border && !m.text && !m.svg) issues.push('claim marker has no border, text or icon: invisible in forced colours')
    }

    await openEvents(page, 'Rudul Sah', 'timeline')
    await page.getByTestId('timeline-view').waitFor()
    await shot('timeline')
    for (const b of await invisibleSvg(page, '[data-testid="timeline-view"] svg')) issues.push(`timeline: ${b}`)

    await openEvents(page, 'Rudul Sah', 'graph')
    await page.getByRole('group', { name: /^Relation graph/ }).waitFor()
    await shot('graph')
    for (const b of await invisibleSvg(page, '[role="group"][aria-label^="Relation graph"]')) issues.push(`graph: ${b}`)

    await page.goto('/analytics')
    await page.getByRole('heading', { level: 1 }).waitFor()
    await page.waitForTimeout(1500)
    await shot('analytics')
    // Known, not fixed (REVIEW_FINDINGS A11): the provision graph's faint non-shared links
    // and the --chart-2 gold are under 3:1 on a light canvas; the same data is in its table view.
    const known = (await invisibleSvg(page, 'svg[aria-label="Judgment and provision network"]')).map((b) => `provision graph: ${b}`)
    await info.attach(`${theme}-known.txt`, { body: known.join('\n') || 'none', contentType: 'text/plain' })

    await ctx.close()
    console.log(`[forced colors, ${theme}] ${issues.length ? `\n  ${issues.join('\n  ')}` : 'no issues'}${known.length ? ` (known: ${known.join('; ')})` : ''}`)
    expect(issues).toEqual([])
  })
}

test('reduced motion: transitions and animations are effectively off', async ({ browser }) => {
  const ctx = await newContext(browser, { reducedMotion: 'reduce', width: 390, height: 844 })
  const page = await ctx.newPage()
  await openSavedAnswer(page, 'temporal')
  expect(await page.evaluate(() => matchMedia('(prefers-reduced-motion: reduce)').matches)).toBe(true)
  await page.locator('button[data-citation]').first().click() // bottom sheet slides in without reduce
  await page.getByRole('dialog', { name: 'Evidence' }).waitFor()
  const long = await page.evaluate(() =>
    document.getAnimations()
      .map((a) => ({ name: (a as CSSAnimation).animationName ?? (a as CSSTransition).transitionProperty ?? 'waapi', d: Number(a.effect?.getComputedTiming().duration ?? 0), it: a.effect?.getComputedTiming().iterations }))
      .filter((a) => a.d > 20 || a.it === Infinity),
  )
  await ctx.close()
  expect(long, 'no animation longer than 20 ms, none infinite').toEqual([])
})
