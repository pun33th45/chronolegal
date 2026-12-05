// Keyboard-only walkthrough, every browser: palette -> ask -> Tab to a citation chip ->
// open the evidence -> close -> back on the chip; graph nodes with the arrow keys ->
// open the event drawer -> Escape -> back on the node. No mouse is used after page load.
//
// The question is only submitted when KB_ASK=1 is set, and then only in Chromium (one
// real LLM call). Otherwise every browser checks the palette hand-off to the composer and
// continues on a saved answer, so routine runs make no LLM calls.
import { test, expect, type Page } from '@playwright/test'
import { conversations, newContext, openEvents } from './fixtures'

const QUESTION = 'What compensation did the Supreme Court award to Rudul Sah?'
const ASK = process.env.KB_ASK === '1'
// A citation chip [n], or a claim marker when the model wrote no inline [n].
const EVIDENCE_TRIGGER = 'button[data-citation], button[aria-label^="Claim "][aria-label$="Show evidence"]'

/** Press Tab until the focused element matches `selector` (or give up after `max` presses). */
async function tabTo(page: Page, selector: string, max = 120): Promise<number> {
  for (let i = 1; i <= max; i++) {
    await page.keyboard.press('Tab')
    if (await page.evaluate((s) => document.activeElement?.matches(s) ?? false, selector)) return i
  }
  throw new Error(`Tab never reached ${selector} in ${max} presses`)
}

/** Tag the focused element so we can check, later, that focus came back to that very node. */
const markFocused = (page: Page, tag: string) =>
  page.evaluate((t) => document.activeElement?.setAttribute('data-kb', t), tag)
const focusedIs = (page: Page, tag: string) =>
  page.evaluate((t) => document.activeElement?.getAttribute('data-kb') === t, tag)
const describeFocus = (page: Page) =>
  page.evaluate(() => {
    const a = document.activeElement
    return a ? `${a.tagName.toLowerCase()} ${a.getAttribute('aria-label') ?? a.textContent?.trim().slice(0, 40) ?? ''}` : 'none'
  })

test('keyboard walkthrough: palette, ask, citation evidence, graph, drawer', async ({ browser, browserName }, info) => {
  test.setTimeout(240_000)
  const ctx = await newContext(browser, { theme: 'light' })
  const page = await ctx.newPage()
  const log: string[] = []

  // 1. Palette -> "Ask Legal AI Chat" with the keyboard.
  await page.goto('/dashboard')
  await page.getByRole('heading', { level: 1 }).waitFor()
  await page.keyboard.press('Control+k')
  const palette = page.getByRole('combobox')
  await expect(palette).toBeFocused()
  await page.keyboard.type(QUESTION)
  let picked = false
  for (let i = 0; i < 20 && !picked; i++) {
    const sel = (await page.locator('[role="option"][aria-selected="true"]').textContent()) ?? ''
    if (sel.startsWith('Ask Legal AI Chat')) picked = true
    else await page.keyboard.press('ArrowDown')
  }
  expect(picked, 'the Ask option is reachable with the arrow keys').toBe(true)
  await page.keyboard.press('Enter')
  await page.waitForURL(/\/chat\?/)
  const composer = page.getByRole('textbox').last()
  await expect(composer).toHaveValue(QUESTION)
  await expect(composer).toBeFocused()
  log.push('palette -> Ask: composer filled and focused')

  // 2. Submit (KB_ASK=1, Chromium only) or open the saved answer.
  if (ASK && browserName === 'chromium') {
    await page.keyboard.press('Enter')
    await page.getByRole('button', { name: /^Copy$/ }).first().waitFor({ timeout: 150_000 })
    log.push('question submitted with Enter; answer rendered')
  } else {
    await page.goto(conversations().temporal)
    await page.getByRole('button', { name: /^Copy$/ }).first().waitFor({ timeout: 60_000 })
    log.push('saved answer opened (no LLM call in this browser)')
  }
  // The saved answer has inline [n] chips; a fresh answer may only have claim markers.
  const trigger = ASK && browserName === 'chromium' ? EVIDENCE_TRIGGER : 'button[data-citation]'
  await page.locator(trigger).first().waitFor()

  // 3. Tab to a citation chip, open the evidence, close it, focus is back on the chip.
  await page.locator('main').first().focus().catch(() => undefined)
  const toChip = await tabTo(page, trigger)
  await markFocused(page, 'chip')
  log.push(`evidence trigger (${await describeFocus(page)}) reached in ${toChip} Tab presses`)
  await page.keyboard.press('Enter')
  const pane = page.getByRole('complementary', { name: 'Evidence panel' })
  await expect(pane).toBeVisible()
  await expect(pane.getByTestId('evidence-panel')).toBeVisible()
  // Focus moves into the pane; its Close button is the next Tab stop.
  await expect.poll(() => page.evaluate(() => document.activeElement?.getAttribute('aria-label')), { message: 'focus moves into the pane' }).toBe('Evidence panel')
  const toClose = await tabTo(page, '[aria-label="Close evidence panel"]', 3)
  expect(toClose, 'Close is the first stop in the pane').toBe(1)
  log.push(`focus moved into the evidence pane; Close reached in ${toClose} Tab press`)
  await page.keyboard.press('Enter')
  await expect(pane).toBeHidden()
  await expect.poll(() => focusedIs(page, 'chip'), { message: 'focus returns to the chip' }).toBe(true)
  log.push('evidence closed with its button; focus back on the chip')

  // Escape closes the pane and returns to the chip; Escape in the palette closes only the palette.
  await page.keyboard.press('Enter')
  await expect(pane).toBeVisible()
  await expect.poll(() => page.evaluate(() => document.activeElement?.getAttribute('aria-label'))).toBe('Evidence panel')
  await page.keyboard.press('Control+k')
  await expect(page.getByRole('combobox')).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('combobox')).toBeHidden()
  await expect(pane, 'Escape in the palette leaves the pane open').toBeVisible()
  await pane.focus()
  await page.keyboard.press('Escape')
  await expect(pane).toBeHidden()
  await expect.poll(() => focusedIs(page, 'chip'), { message: 'Escape returns focus to the chip' }).toBe(true)
  log.push('Escape closed the pane (focus back on the chip); Escape in the palette left the pane open')

  // 4. Graph: Tab into the node set, move with the arrows, open the drawer, Escape.
  await openEvents(page, 'Rudul Sah', 'graph')
  const graph = page.getByRole('group', { name: /^Relation graph/ })
  await graph.waitFor()
  const toNode = await tabTo(page, '[role="group"][aria-label^="Relation graph"] [role="button"]')
  const first = await describeFocus(page)
  await page.keyboard.press('ArrowRight')
  // Focus moves after a re-render: poll rather than read once.
  await expect.poll(() => describeFocus(page), { message: 'ArrowRight moves to another node' }).not.toBe(first)
  expect(await page.evaluate(() => !!document.activeElement?.closest('[aria-label^="Relation graph"]'))).toBe(true)
  log.push(`graph node reached in ${toNode} Tab presses; ArrowRight moved focus`)
  await markFocused(page, 'node')
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('event-inspector')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('event-inspector')).toBeHidden()
  await expect.poll(() => focusedIs(page, 'node'), { message: 'focus returns to the graph node' }).toBe(true)
  log.push('drawer opened with Enter, closed with Escape; focus back on the node')

  await info.attach('walkthrough.txt', { body: log.join('\n'), contentType: 'text/plain' })
  console.log(`[${browserName}] ${log.join(' | ')}`)
  await ctx.close()
})
