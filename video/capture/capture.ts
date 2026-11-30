// Automated captures of the real front for the video. No manual recording.
// Needs the API (LICITA_TODAY=2026-11-21, :8000) and the front dev server running.
// Usage: npm run capture -- [scene ...]   (BASE=http://localhost:5174 by default)
import { chromium, type Page } from 'playwright'
import { mkdirSync, rmSync } from 'node:fs'

const BASE = process.env.BASE ?? 'http://localhost:5174'
const OUT = 'captures'
const W = 1920
const H = 1080

type Scene = { name: string; run: (page: Page) => Promise<void> }

async function settle(page: Page, ms = 1200) {
  await page.waitForLoadState('networkidle').catch(() => {})
  await page.waitForTimeout(ms)
}

async function shot(page: Page, name: string) {
  await page.screenshot({ path: `${OUT}/${name}.png` })
  console.log(`  ${name}.png`)
}

const SCENES: Scene[] = [
  {
    name: 'today',
    run: async (page) => {
      await page.goto(`${BASE}/app`)
      await settle(page)
      await shot(page, 'today')
    },
  },
  {
    name: 'discard',
    run: async (page) => {
      await page.goto(`${BASE}/app/t/20913966`)
      await settle(page, 2500)
      await shot(page, 'discard')
      // the decision card's citation opens the technical pliego at the quoted page
      await page.getByText('ver en el pliego').first().click()
      await settle(page, 3000)
      await shot(page, 'discard-cited')
    },
  },
  {
    name: 'fit',
    run: async (page) => {
      await page.goto(`${BASE}/app/t/20967809`)
      await settle(page, 2500)
      await shot(page, 'fit')
    },
  },
  {
    // The company moves the tender through its stages by clicking the real stepper. The state change
    // never reaches the backend: the PATCH is answered here and the stage is patched into the GET reply,
    // so the demo database and its history stay untouched.
    name: 'stages',
    run: async (page) => {
      const n = '20967809'
      let stage = 'nueva'
      await page.route(`**/api/tenders/${n}/state`, async (route) => {
        const body = route.request().postDataJSON() as { stage?: string }
        if (body.stage) stage = body.stage
        await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ number: n, stage }) })
      })
      await page.route(`**/api/tenders/${n}`, async (route) => {
        const res = await route.fetch()
        const json = await res.json()
        await route.fulfill({ response: res, json: { ...json, stage } })
      })
      await page.goto(`${BASE}/app/t/${n}`)
      await settle(page, 2500)
      await shot(page, 'stage-0')
      const stepper = page.locator('ol[aria-label="Seguimiento de la oferta"]')
      for (const [i, label] of ['Interesa', 'Preparando oferta', 'Presentada'].entries()) {
        await stepper.getByRole('button', { name: label, exact: true }).click()
        await page.waitForTimeout(900)
        await shot(page, `stage-${i + 1}`)
      }
    },
  },
  {
    name: 'search',
    run: async (page) => {
      await page.goto(`${BASE}/app/buscar`)
      await settle(page)
      await shot(page, 'search')
      // a real search over the 21 Nov feed; analyses are replayed from runs/ ($0)
      await page.locator('main').getByRole('button', { name: 'Buscar licitaciones' }).click()
      for (let i = 1; i <= 6; i++) {
        await page.waitForTimeout(5000)
        await shot(page, `search-live-${i}`)
      }
    },
  },
]

async function main() {
  const only = process.argv.slice(2)
  mkdirSync(OUT, { recursive: true })
  // The installed Chrome, not Playwright's bundled Chromium 131: pdf.js 5 (react-pdf 11)
  // fails on that older engine and the error takes the whole tender page down.
  const browser = await chromium.launch({ channel: 'chrome' })
  for (const scene of SCENES.filter((s) => only.length === 0 || only.includes(s.name))) {
    console.log(scene.name)
    const ctx = await browser.newContext({
      viewport: { width: W, height: H },
      deviceScaleFactor: 2, // the camera zooms up to ~2x into the captures: keep them sharp
      locale: 'es-ES',
      colorScheme: 'light',
      recordVideo: { dir: `${OUT}/clips/${scene.name}`, size: { width: W, height: H } },
    })
    await ctx.addInitScript(() => {
      localStorage.setItem('licita.session', 'dades-i-codi')
      localStorage.setItem('licita.theme', 'light')
    })
    const page = await ctx.newPage()
    page.on('pageerror', (e) => console.log(`  [pageerror] ${e.message}\n${e.stack ?? ''}`))
    page.on('console', (m) => m.type() === 'error' && console.log(`  [console] ${m.text()}`))
    await scene.run(page)
    await ctx.close() // flushes the clip
    await page.video()?.saveAs(`${OUT}/clips/${scene.name}.webm`)
    rmSync(`${OUT}/clips/${scene.name}`, { recursive: true, force: true })
  }
  await browser.close()
}

main().catch((e) => {
  console.error(e)
  process.exit(1)
})
