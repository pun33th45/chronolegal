// Signs a dedicated screenshot/test account in through the app's real login
// form and saves the browser session (localStorage tokens) for the
// screenshot script. No manual sign-in needed.
//
// Credentials live in ACCOUNT_FILE (JSON: {"email", "password", "username"}),
// which must be OUTSIDE the repository. If the file does not exist, a random
// account is generated, registered through the app's own API
// (POST /api/v1/auth/register — same validation and hashing as a normal
// sign-up) and written to ACCOUNT_FILE. The password is never printed.
//
// The account is an ordinary non-admin user. It sees only public judgments:
// start the backend with PUBLIC_UPLOADER_IDS set to the accounts that
// uploaded them (see docs/demo-sprint/DEMO_SCRIPT.md), or the Library is empty.
//
//   BASE_URL=http://127.0.0.1:4173 \
//   ACCOUNT_FILE=/outside/repo/account.json AUTH_STATE=/outside/repo/state.json \
//   node e2e/test-account.mjs
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { randomBytes } from 'node:crypto'
import { resolve, sep } from 'node:path'
import { chromium } from '@playwright/test'

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4173'
const api = process.env.API_URL ?? 'http://127.0.0.1:8000/api/v1'
const accountFile = process.env.ACCOUNT_FILE
const statePath = process.env.AUTH_STATE
const repo = resolve(new URL('../..', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1'))

for (const [name, p] of [['ACCOUNT_FILE', accountFile], ['AUTH_STATE', statePath]]) {
  if (!p) {
    console.error(`Set ${name} to a file path outside the repository.`)
    process.exit(2)
  }
  if (resolve(p).toLowerCase().startsWith(repo.toLowerCase() + sep)) {
    console.error(`${name} must be outside the repository (it holds credentials or live tokens).`)
    process.exit(2)
  }
}

let account
if (existsSync(accountFile)) {
  account = JSON.parse(readFileSync(accountFile, 'utf8'))
} else {
  const tag = randomBytes(4).toString('hex')
  account = {
    email: process.env.ACCOUNT_EMAIL ?? `ui-screenshots-${tag}@chronolegal-demo.com`,
    username: `ui_screenshots_${tag}`,
    // Meets the sign-up rules: ≥ 8 chars, an uppercase letter and a digit.
    password: `Ss${randomBytes(18).toString('base64url')}9`,
  }
  const res = await fetch(`${api}/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...account, full_name: 'UI Screenshots' }),
  })
  if (res.status !== 201) {
    console.error(`Registration failed: HTTP ${res.status} ${(await res.text()).slice(0, 200)}`)
    process.exit(1)
  }
  writeFileSync(accountFile, JSON.stringify(account), { mode: 0o600 })
  console.log(`Registered ${account.email}; credentials saved to ACCOUNT_FILE.`)
}

const browser = await chromium.launch()
const context = await browser.newContext({ viewport: { width: 1280, height: 860 } })
const page = await context.newPage()
await page.goto(`${base}/login`)
await page.getByRole('textbox', { name: 'Email' }).fill(account.email)
await page.locator('input[type=password]').first().fill(account.password)
await page.locator('form button[type=submit]').last().click()
await page.waitForURL((u) => !/\/(login|register|auth)\b/.test(u.pathname), { timeout: 30_000 })
await page.waitForTimeout(1000)
await context.storageState({ path: statePath })
console.log(`Signed in as ${account.email}; session saved to AUTH_STATE.`)
await browser.close()
