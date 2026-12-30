import fs from 'node:fs'
import path from 'node:path'
import { spawn } from 'node:child_process'
import { chromium } from 'playwright'
import { buildApiMock } from './mock_fixtures.mjs'

const PREVIEW_PORT = Number(process.env.PREVIEW_PORT || 4173)
const EXTERNAL_BASE_URL = process.env.BASE_URL || ''
const BASE_URL = EXTERNAL_BASE_URL || `http://127.0.0.1:${PREVIEW_PORT}`
const SCREENSHOT_DIR = path.resolve(process.cwd(), 'test-results', 'responsive')

const VIEWPORTS = [
  { name: '360x812', width: 360, height: 812 },
  { name: '390x844', width: 390, height: 844 },
  { name: '667x375', width: 667, height: 375 },
  { name: '768x1024', width: 768, height: 1024 },
  { name: '1280x720', width: 1280, height: 720 },
  { name: '2560x1440', width: 2560, height: 1440 }
]

const AUTH_ROUTES = [
  'dashboard', 'business', 'annual', 'product', 'own_magazines',
  'user', 'region', 'channel', 'subscription', 'pay', 'school',
  'targets', 'silent_merchants', 'screen', 'platform', 'users',
  'tax', 'detail', 'finance', 'reconciliation'
]

async function waitForServer(url, timeoutMs = 15000) {
  const start = Date.now()
  while (Date.now() - start < timeoutMs) {
    try {
      const resp = await fetch(url)
      if (resp.ok || resp.status === 404) return
    } catch (_) {}
    await new Promise(r => setTimeout(r, 250))
  }
  throw new Error(`预览服务启动超时: ${url}`)
}

function startPreviewServer() {
  const viteBin = path.resolve(process.cwd(), 'node_modules', 'vite', 'bin', 'vite.js')
  return spawn(process.execPath, [viteBin, 'preview', '--host', '127.0.0.1', '--port', String(PREVIEW_PORT), '--strictPort'], {
    stdio: 'pipe',
    env: process.env
  })
}

async function main() {
  let previewProc = null
  const failures = []
  let browser = null

  try {
    if (!EXTERNAL_BASE_URL) {
      previewProc = startPreviewServer()
      await waitForServer(BASE_URL)
    }

    fs.rmSync(SCREENSHOT_DIR, { recursive: true, force: true })
    browser = await chromium.launch()

    // 1) 未登录 Login 页巡检
    const loginCtx = await browser.newContext({ viewport: VIEWPORTS[0] })
    const loginPage = await loginCtx.newPage()
    await loginPage.route('**/api/**', async (route) => {
      const url = new URL(route.request().url())
      const payload = buildApiMock(url.pathname, route.request().method(), route.request().postData())
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(payload) })
    })
    for (const vp of VIEWPORTS) {
      const pageErrors = []
      const consoleErrors = []
      const onPageErr = (e) => pageErrors.push(String(e))
      const onConsoleErr = (m) => { if (m.type() === 'error') consoleErrors.push(m.text()) }
      loginPage.on('pageerror', onPageErr)
      loginPage.on('console', onConsoleErr)

      await loginPage.setViewportSize({ width: vp.width, height: vp.height })
      await loginPage.goto(`${BASE_URL}/#/`, { waitUntil: 'networkidle' })
      await loginPage.waitForTimeout(250)

      const metrics = await loginPage.evaluate(() => {
        const overflowX = document.documentElement.scrollWidth - window.innerWidth
        const submitBtn = document.querySelector('.g-submit')
        const submitBottom = submitBtn ? submitBtn.getBoundingClientRect().bottom : 0
        return { overflowX, submitBottom }
      })

      loginPage.off('pageerror', onPageErr)
      loginPage.off('console', onConsoleErr)

      const badLandscape = vp.name === '667x375' && metrics.submitBottom > 375
      if (metrics.overflowX > 1 || badLandscape || pageErrors.length > 0 || consoleErrors.length > 0) {
        fs.mkdirSync(SCREENSHOT_DIR, { recursive: true })
        await loginPage.screenshot({ path: path.join(SCREENSHOT_DIR, `login_${vp.name}.png`), fullPage: true })
        failures.push({ route: 'login', viewport: vp.name, ...metrics, pageErrors, consoleErrors })
        console.error(`[FAIL] ${vp.name} login`, metrics, pageErrors, consoleErrors)
      } else {
        console.log(`[PASS] ${vp.name} login`)
      }
    }
    await loginCtx.close()

    // 2) 登录后全部 19 个路由巡检
    const ctx = await browser.newContext({ viewport: VIEWPORTS[4] })
    await ctx.addInitScript(() => {
      localStorage.setItem('qrzd_token', 'ci-mock-token')
    })
    const page = await ctx.newPage()
    await page.route('**/api/**', async (route) => {
      const url = new URL(route.request().url())
      const payload = buildApiMock(url.pathname, route.request().method(), route.request().postData())
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(payload) })
    })

    await page.goto(`${BASE_URL}/#/dashboard`, { waitUntil: 'networkidle' })
    await page.waitForSelector('.app-shell', { timeout: 15000 })

    for (const vp of VIEWPORTS) {
      await page.setViewportSize({ width: vp.width, height: vp.height })
      for (const routeName of AUTH_ROUTES) {
        const pageErrors = []
        const consoleErrors = []
        const onPageErr = (e) => pageErrors.push(String(e))
        const onConsoleErr = (m) => { if (m.type() === 'error') consoleErrors.push(m.text()) }
        page.on('pageerror', onPageErr)
        page.on('console', onConsoleErr)

        await page.goto(`${BASE_URL}/#/${routeName}`, { waitUntil: 'networkidle' })
        await page.waitForTimeout(450)

        const metrics = await page.evaluate(() => {
          const overflowX = document.documentElement.scrollWidth - window.innerWidth
          const badCharts = Array.from(document.querySelectorAll('.echart-box')).filter((el) => {
            const style = window.getComputedStyle(el)
            if (style.display === 'none' || style.visibility === 'hidden') return false
            const r = el.getBoundingClientRect()
            return r.width <= 0 || r.height <= 0
          }).length
          return { overflowX, badCharts }
        })

        page.off('pageerror', onPageErr)
        page.off('console', onConsoleErr)

        if (metrics.overflowX > 1 || metrics.badCharts > 0 || pageErrors.length > 0 || consoleErrors.length > 0) {
          fs.mkdirSync(SCREENSHOT_DIR, { recursive: true })
          await page.screenshot({ path: path.join(SCREENSHOT_DIR, `${routeName}_${vp.name}.png`), fullPage: true })
          failures.push({ route: routeName, viewport: vp.name, ...metrics, pageErrors, consoleErrors })
          console.error(`[FAIL] ${vp.name} #/${routeName}`, metrics, pageErrors, consoleErrors)
        } else {
          console.log(`[PASS] ${vp.name} #/${routeName}`)
        }
      }
    }
    await ctx.close()
  } finally {
    if (browser) await browser.close()
    if (previewProc && !previewProc.killed) previewProc.kill()
  }

  if (failures.length > 0) {
    console.error(`\n共发现 ${failures.length} 处巡检失败！截图已输出至 ${SCREENSHOT_DIR}`)
    process.exit(1)
  }
  console.log(`\n全站 ${AUTH_ROUTES.length} 路由 × ${VIEWPORTS.length} 档视口巡检全部通过！`)
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
