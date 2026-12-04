// Before/after screenshots of ChronoLegal with the real backend and real data.
//
//   BASE_URL=http://localhost:5173  AUTH_STATE=/outside/repo/state.json \
//   CONV_FILE=/outside/repo/conversations.json  OUT=../docs/screenshots/after \
//   ASK=1 node e2e/screenshots.mjs
//
// AUTH_STATE comes from e2e/test-account.mjs (same origin as BASE_URL).
// ASK=1 asks the three chat questions through the chat UI (three LLM calls)
// and records the conversation ids in CONV_FILE; without ASK the saved
// conversations are reopened, so a second run (another build, dark mode)
// makes no chat LLM calls. The Compare capture runs one real comparison.
// If the LLM is rate-limited the chat captures are skipped, never faked.
// ONLY=library,search limits the run to some captures.
//
// API calls go to BASE_URL/api/v1 (the Vite dev/preview proxy), so no CORS
// configuration is needed for the screenshot origin.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { chromium } from '@playwright/test'

const base = (process.env.BASE_URL ?? 'http://localhost:5173').replace(/\/+$/, '')
const statePath = process.env.AUTH_STATE
const convFile = process.env.CONV_FILE
const out = process.env.OUT ?? 'screenshots'
const ask = process.env.ASK === '1'
const only = process.env.ONLY ? new Set(process.env.ONLY.split(',')) : null
if (!statePath || !convFile) {
  console.error('Set AUTH_STATE and CONV_FILE (both outside the repository).')
  process.exit(2)
}
mkdirSync(out, { recursive: true })

const QUESTIONS = {
  factual: {
    caseName: 'D.K. Basu',
    q: 'What requirements did the Supreme Court lay down for the police when arresting or detaining a person?',
  },
  temporal: {
    caseName: 'Rudul Sah',
    q: 'What happened to Rudul Sah between his acquittal and his release, and how long was he kept in prison after he was acquitted?',
  },
  unanswerable: {
    caseName: null,
    q: 'What did the Supreme Court hold about the basic structure doctrine in Kesavananda Bharati v. State of Kerala?',
  },
}

const browser = await chromium.launch()
const log = []
const note = (m) => { console.log(m); log.push(m) }

async function context(theme = 'light', withAuth = true) {
  const ctx = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    colorScheme: theme,
    reducedMotion: 'reduce',
    ...(withAuth ? { storageState: statePath } : {}),
  })
  await ctx.addInitScript((t) => localStorage.setItem('chronolegal-theme', t), theme)
  return ctx
}

/** Screenshot the page; `full` grows the viewport to the scrolled content
 *  (the app scrolls inside <main>, so Playwright's fullPage alone is not enough). */
async function shoot(page, name, { full = false, max = 3200 } = {}) {
  if (full) {
    const h = await page.evaluate(() => {
      const m = document.querySelector('main')
      return m ? m.scrollHeight + (document.querySelector('header')?.getBoundingClientRect().height ?? 56) : document.body.scrollHeight
    })
    await page.setViewportSize({ width: page.viewportSize().width, height: Math.min(max, Math.max(900, Math.ceil(h))) })
    await page.waitForTimeout(600)
  }
  await page.screenshot({ path: `${out}/${name}.png` })
  note(`saved ${name}.png`)
  await page.setViewportSize({ width: 1440, height: 900 })
}

async function api(page, path) {
  return page.evaluate(async (p) => {
    const raw = localStorage.getItem('chronolegal-auth')
    const token = raw ? JSON.parse(raw).state?.accessToken : null
    const r = await fetch(`/api/v1${p}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
    return r.ok ? r.json() : { error: r.status }
  }, path)
}

const want = (name) => !only || only.has(name)

// ── Landing (signed out) ──────────────────────────────────────────────────
if (want('landing')) {
  const ctx = await context('light', false)
  const p = await ctx.newPage()
  await p.goto(`${base}/`)
  await p.waitForTimeout(2500)
  await p.screenshot({ path: `${out}/landing.png` })
  note('saved landing.png')
  await ctx.close()
}

const ctx = await context('light')
const page = await ctx.newPage()
await page.goto(`${base}/dashboard`)
await page.waitForTimeout(2500)
if (/\/login/.test(page.url())) {
  console.error('AUTH_STATE is not signed in for this origin; run e2e/test-account.mjs first.')
  process.exit(1)
}
const cases = await api(page, '/cases/?page_size=100')
if (!Array.isArray(cases)) {
  console.error('Could not list cases', cases)
  process.exit(1)
}
const caseId = (name) => cases.find((c) => c.case_name.includes(name))?.case_id
const rudul = caseId('Rudul Sah')

// ── Chat ──────────────────────────────────────────────────────────────────
let conversations = existsSync(convFile) ? JSON.parse(readFileSync(convFile, 'utf8')) : {}
if (ask) {
  for (const [key, { caseName, q }] of Object.entries(QUESTIONS)) {
    if (!want(`chat-${key}`)) continue
    if (conversations[key]) continue // asked before: reuse, no new LLM call
    const id = caseName ? caseId(caseName) : null
    const name = id ? cases.find((c) => c.case_id === id).case_name : null
    const qs = new URLSearchParams({ q, ...(id ? { case: id, name } : {}) })
    await page.goto(`${base}/chat?${qs}`)
    await page.waitForTimeout(1500)
    await page.getByRole('button', { name: 'Send question' }).click()
    const t0 = Date.now()
    const done = await Promise.race([
      page.getByRole('button', { name: /^Copy$/ }).first().waitFor({ timeout: 240_000 }).then(() => 'ok'),
      page.getByText(/rate.?limit|too many requests|try again later/i).first().waitFor({ timeout: 240_000 }).then(() => 'limited'),
    ]).catch(() => 'timeout')
    const m = page.url().match(/\/chat\/[0-9a-f-]{36}[^#]*/)
    if (done !== 'ok' || !m) {
      note(`chat-${key}: ${done} after ${Math.round((Date.now() - t0) / 1000)} s — skipped, not faked`)
      continue
    }
    conversations[key] = m[0] // path + query: the case scope lives in the URL
    note(`chat-${key}: answered in ${Math.round((Date.now() - t0) / 1000)} s`)
  }
  writeFileSync(convFile, JSON.stringify(conversations, null, 2))
}

async function openChat(p, key) {
  const path = conversations[key]
  if (!path) return false
  await p.goto(`${base}${path}`)
  await p.waitForTimeout(4000)
  // Start at the question rather than the end of the answer.
  const q = p.getByText(QUESTIONS[key].q, { exact: true }).last()
  if (await q.count()) await q.evaluate((el) => el.scrollIntoView({ block: 'start' }))
  await p.waitForTimeout(500)
  return true
}

for (const key of Object.keys(QUESTIONS)) {
  if (!want(`chat-${key}`)) continue
  if (await openChat(page, key)) await shoot(page, `chat-${key}`)
  else note(`chat-${key}: no saved conversation — skipped`)
}

// ── Events & Graph (Rudul Sah: its timeline is already extracted) ─────────
if (rudul && want('events')) {
  await page.goto(`${base}/cases/${rudul}?tab=events`)
  await page.waitForTimeout(5000)
  await shoot(page, 'events-timeline')
  for (const view of ['graph', 'table']) {
    const btn = page.getByRole('radio', { name: new RegExp(`^${view}$`, 'i') }).or(page.getByRole('button', { name: new RegExp(`^${view}( view)?$`, 'i') })).first()
    if (await btn.count()) {
      await btn.click()
      await page.waitForTimeout(2500)
      await shoot(page, `events-${view}`)
    } else note(`events-${view}: no ${view} view in this build`)
  }
  const row = page.locator('table tbody tr').nth(2)
  if (await row.count()) {
    await row.click()
    await page.waitForTimeout(1500)
    await shoot(page, 'events-drawer')
  } else note('events-drawer: no event table to open an event from')
}

// ── Case page ─────────────────────────────────────────────────────────────
if (rudul && want('case')) {
  await page.goto(`${base}/cases/${rudul}`)
  await page.waitForTimeout(4000)
  await shoot(page, 'case-sidebar')
}

// ── Library, Search, Compare, Analytics ───────────────────────────────────
if (want('library')) {
  await page.goto(`${base}/knowledge-base`)
  await page.waitForTimeout(3000)
  await shoot(page, 'library', { full: true })
}
if (want('search')) {
  await page.goto(`${base}/search?q=compensation+for+illegal+detention`)
  await page.waitForSelector('text=/Rudul Sah/', { timeout: 60_000 }).catch(() => {})
  await page.waitForTimeout(1500)
  await shoot(page, 'search', { full: true, max: 2000 })
}
if (want('compare')) {
  await page.goto(`${base}/compare`)
  for (const [label, text] of [['Case A', 'Rudul Sah'], ['Case B', 'D.K. Basu']]) {
    const sel = page.getByLabel(label, { exact: true })
    const opt = sel.locator('option', { hasText: text }).first()
    await opt.waitFor({ state: 'attached', timeout: 30_000 })
    await sel.selectOption(await opt.getAttribute('value'))
  }
  await page.getByRole('button', { name: /^Compare( Cases)?$/ }).click()
  const ok = await page.getByText(/Evidence|How are these judgments related/).first().waitFor({ timeout: 180_000 }).then(() => true, () => false)
  await page.waitForTimeout(1500)
  if (ok) await shoot(page, 'compare', { full: true })
  else note('compare: no result within 180 s — skipped')
}
if (want('analytics')) {
  await page.goto(`${base}/analytics`)
  await page.waitForTimeout(5000)
  await shoot(page, 'analytics', { full: true })
}
await ctx.close()

// ── Dark mode: temporal chat and timeline ─────────────────────────────────
if (want('dark')) {
  const dctx = await context('dark')
  const d = await dctx.newPage()
  if (await openChat(d, 'temporal')) await shoot(d, 'dark-chat-temporal')
  if (rudul) {
    await d.goto(`${base}/cases/${rudul}?tab=events`)
    await d.waitForTimeout(5000)
    await shoot(d, 'dark-events-timeline')
  }
  await dctx.close()
}

writeFileSync(`${out}/capture-log.txt`, `${log.join('\n')}\n`)
await browser.close()
