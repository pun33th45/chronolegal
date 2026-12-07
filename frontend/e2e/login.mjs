// Opens a visible browser at the ChronoLegal login page and waits (up to
// 15 minutes) for you to sign in. The signed-in session (localStorage auth
// tokens) is saved to AUTH_STATE so the screenshot script can reuse it.
// AUTH_STATE must point OUTSIDE the repository: it holds live tokens.
//
//   BASE_URL=http://127.0.0.1:4174 AUTH_STATE=/path/outside/repo/state.json node e2e/login.mjs
import { chromium } from '@playwright/test'

const base = process.env.BASE_URL ?? 'http://127.0.0.1:4174'
const statePath = process.env.AUTH_STATE
if (!statePath) {
  console.error('Set AUTH_STATE to a file path outside the repository.')
  process.exit(2)
}

const browser = await chromium.launch({ headless: false })
const context = await browser.newContext({ viewport: { width: 1280, height: 860 } })
const page = await context.newPage()
await page.goto(`${base}/login`)
console.log('Waiting for sign-in in the opened browser window…')
await page.waitForURL((u) => !/\/(login|register|auth)\b/.test(u.pathname) && u.pathname !== '/', { timeout: Number(process.env.LOGIN_TIMEOUT_MIN ?? 15) * 60_000 })
await page.waitForTimeout(1500)
await context.storageState({ path: statePath })
console.log('Signed in; session saved.')
await browser.close()
