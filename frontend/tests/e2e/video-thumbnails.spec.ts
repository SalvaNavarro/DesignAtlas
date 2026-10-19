import { expect, test, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const clip = readFileSync(fileURLToPath(new URL('../fixtures/thumbnail.mp4', import.meta.url)))
const poster = 'data:image/svg+xml,%3Csvg xmlns="http://www.w3.org/2000/svg" width="640" height="480"%3E%3Crect width="640" height="480" fill="teal"/%3E%3C/svg%3E'
const tasks = Array.from({ length: 48 }, (_, index) => ({
  projectId: 'video', taskNo: index, taskYear: 2026, name: `Video task ${index}`,
  thumbnailUrl: poster, thumbnailVideoUrl: `/test-video/${index}.mp4`,
  hasLocalContent: true, projectName: 'Video performance', link: null,
}))

async function mockGrid(page: Page) {
  const requests = new Set<string>()
  await page.route('**/test-video/*.mp4', async (route) => {
    requests.add(route.request().url())
    await route.fulfill({ contentType: 'video/mp4', body: clip })
  })
  await page.route('**/api/categories', (route) => route.fulfill({ json: { categories: [] } }))
  await page.route(/\/api\/tasks(?:\?.*)?$/, async (route) => {
    const url = new URL(route.request().url())
    const limit = Number(url.searchParams.get('limit') ?? 24)
    const offset = Number(url.searchParams.get('offset') ?? 0)
    await route.fulfill({ json: { tasks: tasks.slice(offset, offset + limit), total: tasks.length,
      limit, offset, hasMore: offset + limit < tasks.length } })
  })
  return requests
}

for (const viewport of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
  test(`only loads visible videos and plays silently at ${viewport.width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize(viewport)
    const requests = await mockGrid(page)
    await page.goto('/')
    const players = page.locator('.home-work-card video')
    const first = players.first()
    await expect(first).toHaveCSS('opacity', '1')
    expect(await first.evaluate((element: HTMLVideoElement) => ({
      paused: element.paused, muted: element.muted, loop: element.loop, inline: element.playsInline,
    }))).toEqual({ paused: false, muted: true, loop: true, inline: true })
    await page.screenshot({ path: testInfo.outputPath('video-grid.png') })
    await expect(players.nth(20)).not.toHaveAttribute('src')
    const visibleCount = await players.evaluateAll((elements) => elements.filter((element) => {
      const bounds = element.getBoundingClientRect()
      return bounds.top < innerHeight && bounds.bottom > 0
    }).length)
    expect(requests.size).toBe(visibleCount)
    expect(requests.size).toBeLessThan(await players.count())
    await page.evaluate(() => {
      Object.defineProperty(document, 'hidden', { configurable: true, value: true })
      document.dispatchEvent(new Event('visibilitychange'))
    })
    await expect(page.locator('.home-work-card video[src]')).toHaveCount(0)
    await page.evaluate(() => {
      Reflect.deleteProperty(document, 'hidden')
      document.dispatchEvent(new Event('visibilitychange'))
    })
    await expect(first).toHaveCSS('opacity', '1')
    await players.nth(20).scrollIntoViewIfNeeded()
    await expect(players.nth(20)).toHaveCSS('opacity', '1')
    await expect(first).not.toHaveAttribute('src')
    expect(await first.evaluate((element: HTMLVideoElement) => element.paused)).toBe(true)
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await expect(page.locator('.home-work-card video[src]')).toHaveCount(0)
  })
}

test('reduced motion loads no videos and shows posters', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const requests = await mockGrid(page)
  await page.goto('/')
  await expect(page.locator('.home-work-card img').first()).toBeVisible()
  await expect(page.locator('.home-work-card video').first()).toBeAttached()
  await expect(page.locator('.home-work-card video[src]')).toHaveCount(0)
  expect(requests.size).toBe(0)
})

test('blocked autoplay retains the poster and card link', async ({ page }) => {
  await page.addInitScript(() => {
    HTMLMediaElement.prototype.play = () => Promise.reject(new DOMException('Blocked', 'NotAllowedError'))
  })
  await mockGrid(page)
  await page.goto('/')
  const first = page.locator('.home-work-card-link').first()
  await expect(first.locator('video')).not.toHaveAttribute('src')
  await expect(first.locator('video')).toHaveCSS('opacity', '0')
  await expect(first.locator('img')).toBeVisible()
  await expect(first).toHaveAttribute('href', '/tasks/video/0')
})


test('loader optimizes a selected video and retains it after a failed replacement', async ({ page }) => {
  await page.route('**/api/loader/options', (route) => route.fulfill({ json: {
    projects: [{ projectId: 'video', name: 'Video', year: 2026, confidential: false }],
    categories: [{ categoryId: 1, name: 'Knowledge' }],
    visibility: [{ visibilityId: 1, name: 'Internal' }], users: [],
  } }))
  let finishSave = () => {}
  const pendingSave = new Promise<void>((resolve) => { finishSave = resolve })
  let saves = 0
  await page.route(/\/api\/loader\/drafts(?:\/\d+)?$/, async (route) => {
    if (++saves > 2) {
      await route.fulfill({ status: 400, json: { message: 'Could not optimize this video.' } })
      return
    }
    if (saves === 2) {
      expect(route.request().postDataBuffer()?.includes(Buffer.from('replacement-content'))).toBe(true)
    }
    await pendingSave
    await route.fulfill({ status: 201, json: {
      draftId: 1, status: 'active', intent: 'create_task', title: 'Video test',
      payload: { projectMode: 'existing', projectSelect: 'video', taskName: 'Video test',
        categoryId: '1', visibilityId: '1', selectedPeople: [], blocks: [],
        thumbnail: { draftMedia: { draftMediaId: saves, filename: `thumbnail-test-${saves}.mp4`,
          originalFilename: 'clip.mp4', contentType: 'video/mp4', byteSize: clip.length,
          url: `/api/loader/draft-media/${saves}`, posterUrl: `/api/loader/draft-media/${saves}?poster=1` } },
      },
    } })
  })
  await page.route('**/api/loader/draft-media/*', (route) => {
    expect(route.request().headers()['x-loader-password']).toBe('test-password')
    return route.request().url().includes('poster=1')
      ? route.fulfill({ contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480"><rect width="640" height="480" fill="teal"/></svg>' })
      : route.fulfill({ contentType: 'video/mp4', body: clip })
  })
  await page.goto('/loader')
  await page.getByLabel('Password').fill('test-password')
  await page.getByRole('button', { name: 'Unlock loader' }).click()
  await page.getByRole('button', { name: /Create new/ }).click()
  await page.getByLabel('Thumbnail', { exact: true }).setInputFiles({ name: 'clip.mp4', mimeType: 'video/mp4', buffer: clip })
  await expect(page.getByText(/no longer than 20 seconds/)).toBeVisible()
  await page.getByRole('button', { name: 'Save draft', exact: true }).click()
  await expect(page.getByText('Optimizing video...')).toBeVisible()
  finishSave()
  await expect(page.getByText('Saved: clip.mp4')).toBeVisible()
  await expect(page.getByLabel('Thumbnail', { exact: true })).toHaveValue('')
  const preview = page.getByLabel('Task thumbnail preview')
  await preview.scrollIntoViewIfNeeded()
  await expect(preview.locator('video')).toHaveCSS('opacity', '1')
  const previousPoster = await preview.locator('img').getAttribute('src')
  await page.getByLabel('Thumbnail', { exact: true }).setInputFiles({ name: 'clip.mp4', mimeType: 'video/mp4', buffer: Buffer.concat([clip, Buffer.from('replacement-content')]) })
  await expect(page.getByText(/Selected: clip.mp4/)).toBeVisible()
  await page.getByRole('button', { name: 'Save draft', exact: true }).click()
  await expect(preview.locator('img')).not.toHaveAttribute('src', previousPoster!)
  await expect(page.getByLabel('Thumbnail', { exact: true })).toHaveValue('')
  await page.getByLabel('Thumbnail', { exact: true }).setInputFiles({ name: 'broken.mp4', mimeType: 'video/mp4', buffer: Buffer.from('invalid') })
  await page.getByRole('button', { name: 'Save draft', exact: true }).click()
  await expect(page.getByText('Could not optimize this video.')).toBeVisible()
  await expect(page.getByText('Saved: clip.mp4')).toBeVisible()
  await expect(preview.locator('img')).toBeAttached()
})
