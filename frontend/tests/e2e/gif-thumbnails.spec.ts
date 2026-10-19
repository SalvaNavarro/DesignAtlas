import { expect, test } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const gif = readFileSync(fileURLToPath(new URL('../fixtures/thumbnail.gif', import.meta.url)))
const still = 'data:image/svg+xml,%3Csvg xmlns="http://www.w3.org/2000/svg" width="32" height="24"/%3E'

test('GIF thumbnails animate when visible and respect reduced motion', async ({ page }) => {
  let requests = 0
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.route('**/test.gif', async route => {
    requests++
    await route.fulfill({ contentType: 'image/gif', body: gif })
  })
  await page.route('**/api/categories', route => route.fulfill({ json: { categories: [] } }))
  await page.route(/\/api\/tasks(?:\?.*)?$/, route => route.fulfill({ json: {
    tasks: [{ projectId: 'gif', taskNo: 0, taskYear: 2026, name: 'Animated task',
      thumbnailUrl: '/test.gif', thumbnailPosterUrl: still, hasLocalContent: true,
      projectName: 'GIF test', link: null }], total: 1, limit: 24, offset: 0, hasMore: false,
  } }))
  await page.goto('/')
  const image = page.locator('.home-work-card img').first()
  await expect(image).toBeVisible()
  await expect(image).toHaveAttribute('src', still)
  expect(requests).toBe(0)
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await expect(image).toHaveAttribute('src', /\/test.gif$/)
  await expect.poll(() => image.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth)).toBe(32)
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await expect(image).toHaveAttribute('src', still)
})
