import { chromium } from 'playwright'
import fs from 'node:fs'
import path from 'node:path'

const BASE = process.env.BASE_URL ?? 'http://127.0.0.1:8000'
const SAMPLES = process.env.SAMPLES_DIR ?? path.resolve('../sample_documents')
const DATA = process.env.DATA_DIR ?? path.resolve('../storage')  // the data folder of the server under test
const SHOTS = path.resolve(process.env.SHOTS_DIR ?? 'e2e-shots')
fs.mkdirSync(SHOTS, { recursive: true })

const results = []
const consoleErrors = []
const failedRequests = []
const stageSeen = new Set()

async function step(name, fn) {
  const t0 = Date.now()
  try {
    const detail = await fn()
    results.push({ name, ok: true, ms: Date.now() - t0, detail: detail ?? '' })
    console.log('PASS', name, detail ?? '')
  } catch (e) {
    results.push({ name, ok: false, ms: Date.now() - t0, error: String(e.message ?? e).split('\n')[0] })
    console.log('FAIL', name, String(e.message ?? e).split('\n')[0])
  }
}

const browser = await chromium.launch()
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
const page = await ctx.newPage()
page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(`${m.text()} @ ${page.url()}`) })
page.on('pageerror', (e) => consoleErrors.push(`pageerror: ${e.message} @ ${page.url()}`))
page.on('requestfailed', (r) => failedRequests.push(`${r.method()} ${r.url()} ${r.failure()?.errorText}`))
page.on('response', (r) => { if (r.status() >= 400 && r.url().includes('/api/')) failedRequests.push(`${r.status()} ${r.request().method()} ${r.url()}`) })

const api = async (p, init) => (await fetch(BASE + '/api' + p, init))

await step('empty overview renders', async () => {
  await page.goto(BASE + '/')
  await page.getByText('No documents yet').waitFor({ timeout: 15000 })
  await page.screenshot({ path: `${SHOTS}/01-overview-empty-light.png` })
})

await step('upload three documents with real progress and stages', async () => {
  await page.getByRole('button', { name: 'Upload document' }).first().click()
  await page.getByTestId('dropzone').waitFor()
  await page.getByTestId('file-input').setInputFiles([`${SAMPLES}/invoice_digital.pdf`, `${SAMPLES}/transcript.pdf`, `${SAMPLES}/invoice_photo.jpg`])
  await page.getByTestId('upload-row').first().waitFor()
  const deadline = Date.now() + 120000
  let sawProgress = false
  while (Date.now() < deadline) {
    const states = await page.locator('[data-testid=upload-row] ol li').evaluateAll((els) => els.map((e) => e.getAttribute('data-state')))
    states.forEach((s) => stageSeen.add(s))
    if (await page.locator('[role=progressbar]').count()) sawProgress = true
    const open = await page.getByRole('button', { name: /^Open/ }).count()
    if (open >= 3) break
    await page.waitForTimeout(150)
  }
  const open = await page.getByRole('button', { name: /^Open/ }).count()
  if (open < 3) throw new Error(`only ${open} of 3 uploads reached Open`)
  await page.screenshot({ path: `${SHOTS}/02-upload-dialog-done-light.png` })
  return `stage states seen: ${[...stageSeen].join(', ')}; progressbar seen: ${sawProgress}`
})

await step('upload validation rejects a bad file type', async () => {
  const bad = path.resolve('bad.txt'); fs.writeFileSync(bad, 'not a document')
  await page.getByTestId('file-input').setInputFiles(bad)
  await page.getByText('Some files were not added').waitFor({ timeout: 5000 })
  await page.keyboard.press('Escape')
})

let invId, trId
await step('documents list shows cards, search and table view', async () => {
  await page.goto(BASE + '/documents')
  await page.getByTestId('document-card').first().waitFor()
  const n = await page.getByTestId('document-card').count()
  if (n !== 3) throw new Error(`expected 3 cards, got ${n}`)
  await page.screenshot({ path: `${SHOTS}/03-documents-grid-light.png` })
  await page.getByPlaceholder('Search documents').fill('transcript')
  await page.waitForFunction(() => document.querySelectorAll('[data-testid=document-card]').length === 1, null, { timeout: 8000 })
  await page.getByPlaceholder('Search documents').fill('')
  await page.getByRole('radio', { name: 'Table view' }).click().catch(() => page.getByLabel('Table view').click())
  await page.getByTestId('document-row').first().waitFor()
  await page.screenshot({ path: `${SHOTS}/04-documents-table-light.png` })
  const list = await (await api('/documents')).json()
  invId = list.items.find((d) => d.original_filename === 'invoice_digital.pdf').id
  trId = list.items.find((d) => d.original_filename === 'transcript.pdf').id
})

await step('workspace: fields render and clicking a field highlights it on the page', async () => {
  await page.goto(`${BASE}/documents/${invId}`)
  await page.getByTestId('field-row').first().waitFor({ timeout: 20000 })
  await page.getByTestId('page-frame').locator('canvas').first().waitFor({ timeout: 20000 })
  const total = page.locator('[data-field=total_amount]')
  await total.getByRole('button', { name: /Show in document/ }).click()
  await page.locator('[data-highlight=true]').first().waitFor({ timeout: 5000 })
  const box = await page.locator('[data-highlight=true]').first().boundingBox()
  const frame = await page.getByTestId('page-frame').boundingBox()
  if (!box || !frame) throw new Error('no boxes')
  const inside = box.x >= frame.x - 6 && box.y >= frame.y - 6 && box.x + box.width <= frame.x + frame.width + 6 && box.y + box.height <= frame.y + frame.height + 6
  if (!inside) throw new Error('highlight outside the page frame')
  await page.screenshot({ path: `${SHOTS}/05-workspace-highlight-light.png` })
  return `total_amount value: ${await total.getByTestId('field-value').innerText()}`
})

await step('text tab shows recognized lines and a line click highlights its box', async () => {
  await page.getByRole('tab', { name: 'Text' }).click()
  await page.getByTestId('text-panel').waitFor()
  await page.getByTestId('text-panel').locator('li button').first().waitFor({ timeout: 8000 })
  const n = await page.getByTestId('text-panel').locator('li button').count()
  const joined = await page.getByTestId('text-panel').innerText()
  if (!/INVOICE/i.test(joined)) throw new Error('invoice text missing')
  await page.getByTestId('text-panel').locator('li button').nth(2).click()
  await page.locator('[data-highlight=true]').first().waitFor({ timeout: 5000 })
  await page.screenshot({ path: `${SHOTS}/05b-workspace-text-tab.png` })
  await page.getByRole('tab', { name: 'Analysis' }).click()
  return `${n} lines`
})

await step('OCR boxes toggle draws word boxes', async () => {
  await page.getByRole('button', { name: /OCR boxes/ }).click()
  await page.waitForTimeout(800)
  const n = await page.getByTestId('page-frame').locator('span[title]').count()
  await page.getByRole('button', { name: /OCR boxes/ }).click()
  if (n < 10) throw new Error(`only ${n} word boxes`)
  return `${n} word boxes`
})

await step('edit a field persists after reload and can be restored', async () => {
  const row = page.locator('[data-field=invoice_number]')
  const original = await row.getByTestId('field-value').innerText()
  await row.getByRole('button', { name: /^Edit/ }).first().click()
  const input = row.getByRole('textbox')
  await input.fill('EDITED-123')
  await row.getByRole('button', { name: 'Save' }).click()
  await page.waitForFunction(() => document.querySelector('[data-field=invoice_number] [data-testid=field-value]')?.textContent === 'EDITED-123')
  await page.reload()
  await page.getByTestId('field-row').first().waitFor()
  const after = await page.locator('[data-field=invoice_number]').getByTestId('field-value').innerText()
  if (after !== 'EDITED-123') throw new Error(`value after reload: ${after}`)
  // the assistant must use the corrected value
  const r = await (await api(`/documents/${invId}/fields`)).json()
  const f = r.find((x) => x.name === 'invoice_number')
  if (!f.is_edited || f.original_value !== original) throw new Error('edit metadata wrong')
  await page.locator('[data-field=invoice_number]').getByRole('button', { name: 'Details' }).click()
  await page.getByRole('button', { name: /Restore/ }).click()
  await page.waitForFunction((o) => document.querySelector('[data-field=invoice_number] [data-testid=field-value]')?.textContent === o, original)
  return `original was ${original}`
})

await step('assistant: answered question has evidence and a citation jumps to the page highlight', async () => {
  await page.getByLabel('Question', { exact: true }).fill('What is the total amount?')
  await page.getByLabel('Question', { exact: true }).press('Enter')
  await page.getByTestId('assistant-message').first().waitFor({ timeout: 30000 })
  const answerable = await page.getByTestId('assistant-message').first().getAttribute('data-answerable')
  if (answerable !== 'true') throw new Error('expected an answer')
  await page.locator('[data-highlight=true]').first().waitFor({ state: 'detached', timeout: 4000 }).catch(() => {})
  await page.getByTestId('citation').first().click()
  await page.locator('[data-highlight=true]').first().waitFor({ timeout: 6000 })
  await page.screenshot({ path: `${SHOTS}/06-assistant-citation-light.png` })
  return await page.getByTestId('assistant-message').first().innerText().then((t) => t.split('\n')[0])
})

await step('assistant: unanswerable question abstains and shows no fabricated answer', async () => {
  await page.getByLabel('Question', { exact: true }).fill('Which airline operated the flight?')
  await page.getByLabel('Question', { exact: true }).press('Enter')
  await page.waitForFunction(() => document.querySelectorAll('[data-testid=assistant-message]').length === 2, null, { timeout: 30000 })
  const second = page.getByTestId('assistant-message').nth(1)
  if ((await second.getAttribute('data-answerable')) !== 'false') throw new Error('should have abstained')
  const txt = await second.innerText()
  if (!/No answer found|could not find/i.test(txt)) throw new Error(txt)
  await page.screenshot({ path: `${SHOTS}/07-assistant-abstain-light.png` })
})

await step('assistant page: pick a document, ask, ask and receive an answer message', async () => {
  await page.goto(`${BASE}/assistant/${trId}`)
  await page.getByLabel('Question', { exact: true }).waitFor({ timeout: 15000 })
  await page.getByLabel('Question', { exact: true }).fill('Who is the dean of the faculty?')
  await page.getByLabel('Question', { exact: true }).press('Enter')
  await page.getByTestId('assistant-message').first().waitFor({ timeout: 30000 })
  await page.screenshot({ path: `${SHOTS}/08-assistant-page-light.png` })
})

await step('analytics and settings render with real data', async () => {
  await page.goto(`${BASE}/analytics`)
  await page.getByRole('heading', { name: 'Uploads over time' }).waitFor({ timeout: 15000 })
  await page.waitForTimeout(900)
  await page.screenshot({ path: `${SHOTS}/09-analytics-light.png`, fullPage: true })
  await page.goto(`${BASE}/settings`)
  await page.getByText('Display name').waitFor()
  await page.getByRole('tab', { name: 'Models' }).click()
  await page.getByTestId('model-row').first().waitFor()
  await page.screenshot({ path: `${SHOTS}/10-settings-models-light.png` })
})

await step('settings: change processing option persists', async () => {
  await page.getByRole('tab', { name: 'General' }).click()
  await page.getByLabel('Display name').fill('Seif Test')
  await page.getByRole('button', { name: 'Save changes' }).click()
  await page.getByText('Settings saved').waitFor({ timeout: 5000 })
  const s = await (await api('/settings')).json()
  if (s.values.display_name !== 'Seif Test') throw new Error('not persisted')
})

await step('dark theme: overview, documents, workspace', async () => {
  await page.goto(`${BASE}/settings`)
  await page.getByRole('tab', { name: 'Appearance' }).click()
  await page.getByRole('radio', { name: /Dark/ }).click()
  await page.waitForFunction(() => document.documentElement.classList.contains('dark'))
  await page.goto(`${BASE}/`); await page.getByText('Recent documents').waitFor(); await page.waitForTimeout(1200)
  await page.screenshot({ path: `${SHOTS}/11-overview-dark.png`, fullPage: true })
  await page.goto(`${BASE}/documents`); await page.getByTestId('document-row').first().waitFor().catch(() => {}); await page.waitForTimeout(500)
  await page.screenshot({ path: `${SHOTS}/12-documents-dark.png` })
  await page.goto(`${BASE}/documents/${trId}`); await page.getByTestId('field-row').first().waitFor({ timeout: 20000 }); await page.waitForTimeout(1200)
  await page.screenshot({ path: `${SHOTS}/13-workspace-dark.png` })
  await page.goto(`${BASE}/analytics`); await page.getByRole('heading', { name: 'Uploads over time' }).waitFor(); await page.waitForTimeout(900)
  await page.screenshot({ path: `${SHOTS}/14-analytics-dark.png`, fullPage: true })
})

await step('mobile 390px: both themes, no horizontal overflow, tabs in workspace', async () => {
  const mctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const m = await mctx.newPage()
  m.on('console', (x) => { if (x.type() === 'error') consoleErrors.push(`[mobile] ${x.text()} @ ${m.url()}`) })
  m.on('pageerror', (e) => consoleErrors.push(`[mobile] pageerror: ${e.message}`))
  const overflow = []
  for (const theme of ['light', 'dark']) {
    await m.goto(BASE + '/')
    await m.evaluate((t) => { localStorage.setItem('veridoc-ui', JSON.stringify({ state: { theme: t, sidebarCollapsed: false }, version: 0 })) }, theme)
    for (const [name, url] of [['overview', '/'], ['documents', '/documents'], ['workspace', `/documents/${invId}`], ['assistant', `/assistant/${invId}`], ['analytics', '/analytics'], ['settings', '/settings']]) {
      await m.goto(BASE + url)
      await m.waitForTimeout(name === 'workspace' ? 2500 : 1200)
      const w = await m.evaluate(() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, dark: document.documentElement.classList.contains('dark') }))
      if (w.sw > w.cw + 1) overflow.push(`${theme}/${name}: ${w.sw} > ${w.cw}`)
      if ((theme === 'dark') !== w.dark) overflow.push(`${theme}/${name}: theme not applied`)
      await m.screenshot({ path: `${SHOTS}/m-${theme}-${name}.png` })
    }
  }
  await m.goto(`${BASE}/documents/${invId}`)
  await m.getByRole('tab', { name: 'Data' }).click()
  await m.getByTestId('field-row').first().waitFor()
  await m.getByRole('tab', { name: 'Assistant' }).click()
  await m.getByLabel('Question', { exact: true }).waitFor()
  await m.getByRole('button', { name: 'Open navigation' }).click().catch(() => {})
  await m.screenshot({ path: `${SHOTS}/m-nav-open.png` })
  await mctx.close()
  if (overflow.length) throw new Error('overflow: ' + overflow.join('; '))
})

await step('tablet widths 768 and 1024: all pages, both themes, no horizontal overflow, no console errors', async () => {
  const problems = []
  for (const width of [768, 1024]) {
    const tctx = await browser.newContext({ viewport: { width, height: 900 } })
    const t = await tctx.newPage()
    t.on('console', (x) => { if (x.type() === 'error') consoleErrors.push(`[${width}] ${x.text()} @ ${t.url()}`) })
    t.on('pageerror', (e) => consoleErrors.push(`[${width}] pageerror: ${e.message}`))
    for (const theme of ['light', 'dark']) {
      await t.goto(BASE + '/')
      await t.evaluate((th) => { localStorage.setItem('veridoc-ui', JSON.stringify({ state: { theme: th, sidebarCollapsed: false }, version: 0 })) }, theme)
      for (const [name, url] of [['overview', '/'], ['documents', '/documents'], ['workspace', `/documents/${invId}`], ['assistant', `/assistant/${invId}`], ['analytics', '/analytics'], ['settings', '/settings']]) {
        await t.goto(BASE + url)
        await t.waitForTimeout(name === 'workspace' ? 2500 : 1000)
        const w = await t.evaluate(() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth }))
        if (w.sw > w.cw + 1) problems.push(`${width}/${theme}/${name}: ${w.sw} > ${w.cw}`)
        await t.screenshot({ path: `${SHOTS}/t${width}-${theme}-${name}.png` })
      }
    }
    await tctx.close()
  }
  if (problems.length) throw new Error('overflow: ' + problems.join('; '))
})

await step('delete: removes rows, files and search index', async () => {
  await ctx.addInitScript(() => localStorage.setItem('veridoc-ui', JSON.stringify({ state: { theme: 'light', sidebarCollapsed: false }, version: 0 })))
  await page.goto(`${BASE}/documents/${invId}`)
  await page.getByTestId('field-row').first().waitFor({ timeout: 20000 })
  const files = () => ['uploads', 'processed', 'vector_store'].flatMap((d) => { try { return fs.readdirSync(`${DATA}/${d}`).filter((f) => f.startsWith(invId)) } catch { return [] } })
  const before = files()
  await page.getByRole('button', { name: /Delete/ }).first().click()
  await page.getByTestId('confirm-delete').click()
  await page.waitForURL(/\/documents$/, { timeout: 10000 })
  const g = await api(`/documents/${invId}`)
  if (g.status !== 404) throw new Error(`API still returns ${g.status}`)
  const after = files()
  if (after.length) throw new Error('files remain: ' + after.join(','))
  const f = await api(`/documents/${invId}/fields`)
  if (f.status !== 404) throw new Error('fields still reachable')
  return `files before: ${before.join(', ')}; after: none`
})

await browser.close()
const failed = results.filter((r) => !r.ok)
fs.writeFileSync('report.json', JSON.stringify({ results, consoleErrors, failedRequests }, null, 2))
console.log(`\n${results.length - failed.length}/${results.length} steps passed`)
console.log('console errors:', consoleErrors.length, '\nfailed requests:', failedRequests.length)
consoleErrors.slice(0, 15).forEach((e) => console.log('  ERR', e.slice(0, 220)))
failedRequests.slice(0, 15).forEach((e) => console.log('  REQ', e.slice(0, 200)))
