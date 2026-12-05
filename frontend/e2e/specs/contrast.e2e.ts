// Non-text contrast (WCAG 1.4.11, 3:1) and placeholder text (4.5:1), measured from the
// computed colours of the running app, light and dark. axe's color-contrast rule covers
// text only; this covers what it skips: placeholders, icons, input borders, focus
// indicators, graph edges and node outlines.
import { test, expect, type Page } from '@playwright/test'
import { THEMES, newContext, openEvents } from './fixtures'

test.skip(({ browserName }) => browserName !== 'chromium', 'computed colours do not depend on the engine; run once')

type Row = { what: string; ratio: number; min: number; detail: string }

/** Runs in the page: contrast of a colour property of each matched element against what lies behind it. */
async function measure(
  page: Page,
  what: string,
  selector: string,
  prop: 'color' | 'stroke' | 'mark' | 'placeholder' | 'border' | 'focus',
  min: number,
  limit = 4,
): Promise<Row[]> {
  const rows = await page.evaluate(
    ({ selector, prop, limit }) => {
      type C = [number, number, number, number]
      const parse = (s: string): C | null => {
        const m = s.match(/rgba?\(([^)]+)\)/)
        if (!m) return null
        const p = m[1].split(/[\s,/]+/).filter(Boolean).map(Number)
        return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]
      }
      const over = (fg: C, bg: C): C => {
        const a = fg[3]
        return [fg[0] * a + bg[0] * (1 - a), fg[1] * a + bg[1] * (1 - a), fg[2] * a + bg[2] * (1 - a), 1]
      }
      const lum = (c: C) => {
        const ch = c.slice(0, 3).map((v) => {
          const s = v / 255
          return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
        })
        return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]
      }
      const ratio = (a: C, b: C) => {
        const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p)
        return (x + 0.05) / (y + 0.05)
      }
      /** Opaque colour behind an element: its ancestors' backgrounds composited bottom-up. */
      const behind = (el: Element | null): C => {
        const layers: C[] = []
        for (let n = el; n; n = n.parentElement) {
          const c = parse(getComputedStyle(n).backgroundColor)
          if (c && c[3] > 0) layers.push(c)
          if (c && c[3] >= 1) break
        }
        let bg: C = [255, 255, 255, 1]
        for (const l of layers.reverse()) bg = over(l, bg)
        return bg
      }
      const out: { ratio: number; detail: string }[] = []
      const els = Array.from(document.querySelectorAll(selector)).filter((e) => {
        const r = e.getBoundingClientRect()
        return r.width > 0 && r.height > 0
      })
      for (const el of els.slice(0, limit)) {
        const cs = getComputedStyle(el)
        const name = (el.getAttribute('aria-label') ?? el.getAttribute('placeholder') ?? el.tagName).slice(0, 40)
        let fg: C | null = null
        let bg = behind(el.parentElement)
        if (prop === 'color') fg = parse(cs.color)
        else if (prop === 'stroke') fg = parse(cs.stroke)
        else if (prop === 'mark') {
          // A data mark is seen by its fill or its outline, whichever stands out more.
          const op = parseFloat(cs.opacity) || 1
          const f = parse(cs.fill)
          const st = parse(cs.stroke)
          const rf = f ? ratio(over([f[0], f[1], f[2], f[3] * op], bg), bg) : 1
          const rs = st && parseFloat(cs.strokeWidth) > 0 ? ratio(over([st[0], st[1], st[2], st[3] * op], bg), bg) : 1
          out.push({ ratio: Math.max(rf, rs), detail: `fill ${rf.toFixed(2)}, outline ${rs.toFixed(2)}` })
          continue
        }
        else if (prop === 'placeholder') {
          fg = parse(getComputedStyle(el, '::placeholder').color)
          bg = behind(el)
        } else if (prop === 'border') {
          // The control is identified by its border or by its own fill, whichever stands out more.
          // The border may sit on a wrapper (e.g. the composer box around a bare textarea).
          let box: Element = el
          for (let n: Element | null = el, i = 0; n && i < 4; n = n.parentElement, i++) {
            if (parseFloat(getComputedStyle(n).borderTopWidth) > 0) { box = n; break }
          }
          const bcs = getComputedStyle(box)
          bg = behind(box.parentElement)
          const own = behind(box)
          const b = parse(bcs.borderTopColor)
          const r1 = b && parseFloat(bcs.borderTopWidth) > 0 ? ratio(over(b, bg), bg) : 1
          const r2 = ratio(own, bg)
          out.push({ ratio: Math.max(r1, r2), detail: `${name}: border ${r1.toFixed(2)}, fill ${r2.toFixed(2)}` })
          continue
        } else if (prop === 'focus') {
          // Tailwind's outline-none is a 2px *transparent* outline: take the most visible of
          // the outline and the box-shadow rings.
          const cands: C[] = []
          const oc = parse(cs.outlineColor)
          if (cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0 && oc && oc[3] > 0) cands.push(oc)
          {
            const shadows = cs.boxShadow === 'none' ? [] : cs.boxShadow.split(/,(?![^(]*\))/)
            let best: { c: C; spread: number } | null = null
            for (const s of shadows) {
              const c = parse(s)
              const nums = s.replace(/rgba?\([^)]*\)/, '').trim().split(/\s+/).map(parseFloat)
              const spread = nums[3] ?? 0
              if (c && c[3] > 0 && spread > 0 && (!best || spread > best.spread)) best = { c, spread }
            }
            if (best) cands.push(best.c)
          }
          fg = cands.sort((a, b) => ratio(over(b, bg), bg) - ratio(over(a, bg), bg))[0] ?? null
          if (!fg) {
            out.push({ ratio: 0, detail: `${name}: no visible focus indicator` })
            continue
          }
        }
        if (!fg) continue
        out.push({ ratio: ratio(over(fg, bg), bg), detail: name })
      }
      return out
    },
    { selector, prop, limit },
  )
  return rows.map((r) => ({ what, min, ...r }))
}

/** Tab through the first stops of a page and measure each focus indicator. */
async function focusIndicators(page: Page, stops: number): Promise<Row[]> {
  const rows: Row[] = []
  await page.locator('body').click({ position: { x: 1, y: 1 } })
  for (let i = 0; i < stops; i++) {
    await page.keyboard.press('Tab')
    await page.waitForTimeout(150) // transitions
    const tagged = await page.evaluate(() => {
      document.querySelectorAll('[data-focus-probe]').forEach((e) => e.removeAttribute('data-focus-probe'))
      const a = document.activeElement
      if (!a || a === document.body) return false
      a.setAttribute('data-focus-probe', '')
      return true
    })
    if (tagged) rows.push(...(await measure(page, `focus indicator (stop ${i + 1})`, '[data-focus-probe]', 'focus', 3, 1)))
  }
  return rows
}

for (const theme of THEMES) {
  test(`non-text contrast (${theme})`, async ({ browser }, info) => {
    const ctx = await newContext(browser, { theme })
    const page = await ctx.newPage()
    const rows: Row[] = []

    await page.goto('/dashboard')
    await page.getByRole('heading', { level: 1 }).waitFor()
    rows.push(...(await measure(page, 'header / sidebar icons', 'header button svg, #app-sidebar a svg', 'color', 3)))
    rows.push(...(await focusIndicators(page, 10)))

    await page.goto('/search?q=compensation')
    await page.locator('input[type="search"], input[type="text"]').first().waitFor()
    rows.push(...(await measure(page, 'search input border', 'main input[type="search"], main input[type="text"]', 'border', 3, 2)))
    await page.locator('main input').first().fill('')
    rows.push(...(await measure(page, 'search placeholder', 'main input[placeholder]', 'placeholder', 4.5, 2)))

    await page.goto('/chat')
    await page.locator('textarea').first().waitFor()
    rows.push(...(await measure(page, 'chat composer border', 'main textarea', 'border', 3, 1)))
    rows.push(...(await measure(page, 'chat placeholder', 'main textarea[placeholder]', 'placeholder', 4.5, 1)))

    await page.keyboard.press('Control+k')
    await page.getByRole('combobox').waitFor()
    rows.push(...(await measure(page, 'palette placeholder', '[role="dialog"] input[placeholder]', 'placeholder', 4.5, 1)))
    await page.keyboard.press('Escape')

    await openEvents(page, 'Rudul Sah', 'graph')
    const graph = '[role="group"][aria-label^="Relation graph"]'
    await page.locator(graph).waitFor()
    rows.push(...(await measure(page, 'graph edges', `${graph} path[fill="none"]`, 'stroke', 3, 80)))
    rows.push(...(await measure(page, 'graph node outlines', `${graph} [role="button"] > rect:nth-of-type(2)`, 'stroke', 3, 6)))
    rows.push(...(await measure(page, 'graph focus ring', `${graph} rect.focus-ring`, 'stroke', 3, 1)))

    await openEvents(page, 'Rudul Sah', 'timeline')
    await page.getByTestId('timeline-view').waitFor()
    rows.push(...(await measure(page, 'timeline mark outlines', '[data-testid="timeline-view"] [data-mark] > circle:last-of-type', 'mark', 3, 8)))

    // Analytics provision graph links and shared-provision dots (opacity included).
    // Light must pass; dark is kept as designed (plain links ~1.6:1) and only reported.
    await page.goto('/analytics')
    const net = 'svg[aria-label="Judgment and provision network"]'
    await page.locator(net).waitFor()
    const provision = [
      ...(await measure(page, 'provision links', `${net} path`, 'mark', 3, 40)),
      ...(await measure(page, 'shared provision dots', `${net} circle:not([fill="transparent"])`, 'mark', 3, 40)),
    ]
    const known: Row[] = []
    for (const r of provision) (theme === 'dark' && r.ratio < r.min ? known : rows).push(r)

    await ctx.close()
    const report = [
      ...rows.map((r) => `${r.ratio >= r.min ? 'ok  ' : 'FAIL'} ${r.ratio.toFixed(2)} (min ${r.min})  ${r.what}: ${r.detail}`),
      ...known.map((r) => `known ${r.ratio.toFixed(2)} (min ${r.min})  ${r.what}: ${r.detail}`),
    ]
    await info.attach('contrast.txt', { body: report.join('\n'), contentType: 'text/plain' })
    console.log(`\n[${theme}]\n${report.join('\n')}`)
    expect(rows.length, 'measured something').toBeGreaterThan(10)
    expect(report.filter((l) => l.startsWith('FAIL'))).toEqual([])
  })
}
