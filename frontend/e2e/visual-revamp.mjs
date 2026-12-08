// Before/after screenshots for the visual revamp, light AND dark, real backend
// and real data (nothing mocked). Each page is captured in light, then switched
// to dark in place (the same class + storage change the theme toggle makes),
// so dark mode needs no second load and no second LLM call.
//
//   BASE_URL=http://127.0.0.1:4173 AUTH_STATE=/outside/repo/state.json \
//   CONV_FILE=/outside/repo/conversations.json OUT=../docs/screenshots/visual-revamp/after \
//   ASK=1 node e2e/visual-revamp.mjs
//
// AUTH_STATE: from e2e/test-account.mjs, for the BASE_URL origin.
// ASK=1 asks the chat questions once (live LLM) and records the conversations
// in CONV_FILE; later runs (other build) reopen them. Compare runs one real
// comparison per run. Anything that fails is skipped and logged, never faked.
// ONLY=dashboard,library limits the run.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { chromium } from '@playwright/test'

const base = (process.env.BASE_URL ?? 'http://127.0.0.1:4173').replace(/\/+$/, '')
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
const want = (n) => !only || only.has(n)

const QUESTIONS = {
  temporal: {
    caseName: 'Rudul Sah',
    q: 'What happened to Rudul Sah between his acquittal and his release, and how long was he kept in prison after he was acquitted?',
  },
  factual: {
    caseName: 'D.K. Basu',
    q: 'What requirements did the Supreme Court lay down for the police when arresting or detaining a person?',
  },
}

const browser = await chromium.launch()
const log = []
const note = (m) => { console.log(m); log.push(m) }

async function context(withAuth = true) {
  const ctx = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    colorScheme: 'light',
    reducedMotion: 'reduce',
    ...(withAuth ? { storageState: statePath } : {}),
  })
  await ctx.addInitScript(() => localStorage.setItem('chronolegal-theme', 'light'))
  return ctx
}

async function setTheme(page, theme) {
  await page.evaluate((t) => {
    localStorage.setItem('chronolegal-theme', t)
    document.documentElement.classList.toggle('dark', t === 'dark')
    document.documentElement.style.colorScheme = t
  }, theme)
  await page.emulateMedia({ colorScheme: theme })
  await page.waitForTimeout(700)
}

/** Grow the viewport to the scrolled content (the app scrolls inside <main>). */
async function fit(page, max) {
  const h = await page.evaluate(() => {
    const m = document.querySelector('main')
    return m ? m.scrollHeight + (document.querySelector('header')?.getBoundingClientRect().height ?? 56) : document.body.scrollHeight
  })
  await page.setViewportSize({ width: 1440, height: Math.min(max, Math.max(900, Math.ceil(h))) })
  await page.waitForTimeout(500)
}

/** Light then dark of the page as it stands. */
async function both(page, name, { full = false, max = 2600 } = {}) {
  for (const theme of ['light', 'dark']) {
    await setTheme(page, theme)
    if (full) await fit(page, max)
    await page.screenshot({ path: `${out}/${name}-${theme}.png` })
    note(`saved ${name}-${theme}.png`)
  }
  await setTheme(page, 'light')
  await page.setViewportSize({ width: 1440, height: 900 })
}

// ── Signed out: landing, login ────────────────────────────────────────────
for (const [name, path] of [['landing', '/'], ['login', '/login']]) {
  if (!want(name)) continue
  const ctx = await context(false)
  const p = await ctx.newPage()
  await p.goto(`${base}${path}`)
  await p.waitForTimeout(2500)
  await both(p, name)
  await ctx.close()
}

const ctx = await context()
const page = await ctx.newPage()
await page.goto(`${base}/dashboard`)
await page.waitForTimeout(3000)
if (/\/login/.test(page.url())) {
  console.error('AUTH_STATE is not signed in for this origin; run e2e/test-account.mjs first.')
  process.exit(1)
}
const cases = await page.evaluate(async () => {
  const raw = localStorage.getItem('chronolegal-auth')
  const token = raw ? JSON.parse(raw).state?.accessToken : null
  const r = await fetch('/api/v1/cases/?page_size=100', { headers: token ? { Authorization: `Bearer ${token}` } : {} })
  return r.ok ? r.json() : { error: r.status }
})
if (!Array.isArray(cases)) {
  console.error('Could not list cases', cases)
  process.exit(1)
}
const caseId = (n) => cases.find((c) => c.case_name.includes(n))?.case_id
const rudul = caseId('Rudul Sah')

if (want('dashboard')) await both(page, 'dashboard', { full: true })

if (want('library')) {
  await page.goto(`${base}/knowledge-base`)
  await page.waitForTimeout(3000)
  const list = page.getByRole('radio', { name: 'List view' }).or(page.getByRole('button', { name: 'List view' })).first()
  if (await list.count()) await list.click()
  await page.waitForTimeout(800)
  await both(page, 'library-list', { full: true })
  const grid = page.getByRole('radio', { name: 'Grid view' }).or(page.getByRole('button', { name: 'Grid view' })).first()
  if (await grid.count()) {
    await grid.click()
    await page.waitForTimeout(1200)
    await both(page, 'library-grid', { full: true })
    await list.click().catch(() => {}) // leave the stored preference as list
  } else note('library-grid: no grid toggle in this build')
}

// ── Chat (asked once with ASK=1, then reopened) ───────────────────────────
let conversations = existsSync(convFile) ? JSON.parse(readFileSync(convFile, 'utf8')) : {}
if (ask) {
  for (const [key, { caseName, q }] of Object.entries(QUESTIONS)) {
    if (!want(`chat-${key}`) && !want('chat')) continue
    if (conversations[key]) continue
    const id = caseId(caseName)
    if (!id) { note(`chat-${key}: case "${caseName}" not visible — skipped`); continue }
    const name = cases.find((c) => c.case_id === id).case_name
    await page.goto(`${base}/chat?${new URLSearchParams({ q, case: id, name })}`)
    await page.waitForTimeout(1500)
    await page.getByRole('button', { name: 'Send question' }).click()
    const t0 = Date.now()
    const done = await Promise.race([
      page.getByRole('button', { name: /^Copy$/ }).first().waitFor({ timeout: 240_000 }).then(() => 'ok'),
      page.getByText(/rate.?limit|too many requests|try again later/i).first().waitFor({ timeout: 240_000 }).then(() => 'limited'),
    ]).catch(() => 'timeout')
    const m = page.url().match(/\/chat\/[0-9a-f-]{36}[^#]*/)
    if (done !== 'ok' || !m) { note(`chat-${key}: ${done} — skipped, not faked`); continue }
    conversations[key] = m[0]
    note(`chat-${key}: answered in ${Math.round((Date.now() - t0) / 1000)} s (live LLM call)`)
  }
  writeFileSync(convFile, JSON.stringify(conversations, null, 2))
}
for (const key of Object.keys(QUESTIONS)) {
  if (!want(`chat-${key}`) && !want('chat')) continue
  const path = conversations[key]
  if (!path) { note(`chat-${key}: no saved conversation — skipped`); continue }
  await page.goto(`${base}${path}`)
  await page.waitForTimeout(4000)
  const q = page.getByText(QUESTIONS[key].q, { exact: true }).last()
  if (await q.count()) await q.evaluate((el) => el.scrollIntoView({ block: 'start' }))
  await page.waitForTimeout(500)
  await both(page, `chat-${key}`)
}

// ── Case page: Events & Graph ─────────────────────────────────────────────
if (rudul && want('events')) {
  await page.goto(`${base}/cases/${rudul}?tab=events`)
  await page.waitForTimeout(5000)
  const btn = page.getByRole('radio', { name: /^graph$/i }).or(page.getByRole('button', { name: /^graph( view)?$/i })).first()
  if (await btn.count()) {
    await btn.click()
    await page.waitForTimeout(2500)
    await both(page, 'events-graph')
  } else note('events-graph: no graph view in this build')
}

// ── Compare (one real comparison), Analytics ──────────────────────────────
if (want('compare')) {
  await page.goto(`${base}/compare`)
  let picked = true
  for (const [label, text] of [['Case A', 'Rudul Sah'], ['Case B', 'D.K. Basu']]) {
    const sel = page.getByLabel(label, { exact: true })
    const opt = sel.locator('option', { hasText: text }).first()
    const ok = await opt.waitFor({ state: 'attached', timeout: 30_000 }).then(() => true, () => false)
    if (!ok) { picked = false; break }
    await sel.selectOption(await opt.getAttribute('value'))
  }
  if (picked) {
    await page.getByRole('button', { name: /^Compare( Cases)?$/ }).click()
    const ok = await page.getByText(/Evidence|How are these judgments related/).first().waitFor({ timeout: 180_000 }).then(() => true, () => false)
    await page.waitForTimeout(1500)
    if (ok) await both(page, 'compare', { full: true })
    else note('compare: no result within 180 s — skipped')
  } else note('compare: cases not available — skipped')
}
if (want('analytics')) {
  await page.goto(`${base}/analytics`)
  await page.waitForTimeout(6000)
  await both(page, 'analytics', { full: true })
}
await ctx.close()

writeFileSync(`${out}/capture-log.txt`, `${log.join('\n')}\n`)
await browser.close()
