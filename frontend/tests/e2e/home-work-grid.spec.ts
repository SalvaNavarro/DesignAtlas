import { expect, test, type Page, type Route } from '@playwright/test'

interface MockTask {
  projectId: string
  taskNo: number
  taskYear: number
  name: string
  thumbnailUrl: string
  link: null
  hasLocalContent: boolean
  projectName: string
}

const tasks: MockTask[] = [
  {
    projectId: '0888',
    taskNo: 1,
    taskYear: 2026,
    name: 'Multipurpose Structures With A Deliberately Long Editorial Title',
    thumbnailUrl: taskImage('#266fa6'),
    link: null,
    hasLocalContent: true,
    projectName: 'Design Atlas',
  },
  {
    projectId: '0999',
    taskNo: 2,
    taskYear: 2025,
    name: 'Robot Assembly',
    thumbnailUrl: taskImage('#0b6b57'),
    link: null,
    hasLocalContent: true,
    projectName: 'Research',
  },
  {
    projectId: '0777',
    taskNo: 3,
    taskYear: 2024,
    name: 'Nomadic Habitat',
    thumbnailUrl: taskImage('#92433d'),
    link: null,
    hasLocalContent: true,
    projectName: 'Space',
  },
  {
    projectId: '0666',
    taskNo: 4,
    taskYear: 2023,
    name: 'Material Systems',
    thumbnailUrl: taskImage('#5a5f66'),
    link: null,
    hasLocalContent: true,
    projectName: 'Labs',
  },
]

const paginatedTasks = Array.from({ length: 26 }, (_, index) => ({
  projectId: `P${String(index + 1).padStart(4, '0')}`,
  taskNo: index + 1,
  taskYear: 2026 - Math.floor(index / 8),
  name: `Paged Work ${String(index + 1).padStart(2, '0')}`,
  thumbnailUrl: taskImage(index % 2 === 0 ? '#266fa6' : '#5a5f66'),
  link: null,
  hasLocalContent: true,
  projectName: 'Pagination',
}))

const viewports = [
  { name: 'mobile', width: 390, height: 844 },
  { name: 'medium', width: 900, height: 900 },
  { name: 'desktop', width: 1440, height: 1000 },
]

test.describe('Home Work Grid responsive polish', () => {
  for (const viewport of viewports) {
    test(`keeps card text inside visual cards on ${viewport.name}`, async ({ page }) => {
      await mockTasks(page)
      await page.setViewportSize({ width: viewport.width, height: viewport.height })
      await page.goto('/')

      await expect(page.getByRole('heading', { name: tasks[0].name })).toBeVisible()

      const cards = page.locator('.home-work-card').filter({ has: page.locator('.home-work-card__title') })
      const count = await cards.count()
      expect(count).toBeGreaterThan(0)

      for (let index = 0; index < count; index += 1) {
        const cardBox = await cards.nth(index).boundingBox()
        const contentBox = await cards.nth(index).locator('.home-work-card__content').boundingBox()

        expect(cardBox).not.toBeNull()
        expect(contentBox).not.toBeNull()
        expect(contentBox!.x).toBeGreaterThanOrEqual(cardBox!.x)
        expect(contentBox!.y).toBeGreaterThanOrEqual(cardBox!.y)
        expect(contentBox!.x + contentBox!.width).toBeLessThanOrEqual(cardBox!.x + cardBox!.width + 1)
        expect(contentBox!.y + contentBox!.height).toBeLessThanOrEqual(cardBox!.y + cardBox!.height + 1)
      }
    })
  }

  test('loads unique additional Task Pages while scrolling and stops at the end', async ({ page }) => {
    const requestedOffsets: number[] = []
    await mockTasks(page, paginatedTasks, requestedOffsets)
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.goto('/')

    await expect(page.getByRole('heading', { name: 'Paged Work 24' })).toBeAttached()
    await expect(page.getByRole('heading', { name: 'Paged Work 25' })).toHaveCount(0)

    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight))

    await expect(page.getByRole('heading', { name: 'Paged Work 26' })).toBeAttached()
    await expect(page.getByRole('heading', { name: 'Paged Work 25' })).toBeAttached()
    await expect(page.locator('[role="status"]')).toHaveText('All work loaded.')

    const headings = await page.getByRole('heading', { name: /^Paged Work \d+$/ }).allTextContents()
    expect(headings).toHaveLength(26)
    expect(new Set(headings).size).toBe(26)
    expect(requestedOffsets).toContain(0)
    expect(requestedOffsets.filter((offset) => offset === 24)).toHaveLength(1)
    expect(requestedOffsets.every((offset) => offset === 0 || offset === 24)).toBe(true)

    const offsetsAfterEnd = [...requestedOffsets]
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight))
    await page.waitForTimeout(100)
    expect(requestedOffsets).toEqual(offsetsAfterEnd)
  })

  test('uses visible focus and subtle hover image treatment without changing card layout', async ({ page }) => {
    await mockTasks(page)
    await page.goto('/')
    await expect(page.getByRole('heading', { name: tasks[0].name })).toBeVisible()

    const firstLink = page.locator('.home-work-card-link').first()
    const firstImage = firstLink.locator('.home-work-card__media img')
    const beforeBox = await firstLink.boundingBox()

    await firstLink.hover()
    await expect(firstImage).toHaveCSS('transform', /matrix\((1\.0[1-9]|1\.[1-9])/)
    expect(await firstImage.evaluate((element) => getComputedStyle(element).filter)).toContain('brightness')

    const afterBox = await firstLink.boundingBox()
    expect(afterBox?.width).toBe(beforeBox?.width)
    expect(afterBox?.height).toBe(beforeBox?.height)

    for (let index = 0; index < 12; index += 1) {
      if (await firstLink.evaluate((element) => element === document.activeElement)) break
      await page.keyboard.press('Tab')
    }

    await expect(firstLink).toBeFocused()
    await expect(firstLink).toHaveCSS('outline-style', 'solid')
  })

  test('minimises Home Work Grid motion when reduced motion is preferred', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await mockTasks(page)
    await page.goto('/')
    await expect(page.getByRole('heading', { name: tasks[0].name })).toBeVisible()

    const firstLink = page.locator('.home-work-card-link').first()
    const firstImage = firstLink.locator('.home-work-card__media img')

    await firstLink.hover()
    await expect(firstImage).toHaveCSS('transition-duration', '0s')
    await expect(firstImage).toHaveCSS('transform', 'none')
    await expect(firstImage).toHaveCSS('filter', 'none')
  })
})

async function mockTasks(page: Page, taskList = tasks, requestedOffsets: number[] = []) {
  await page.route(/\/api\/tasks(?:\?.*)?$/, async (route) => {
    const requestUrl = new URL(route.request().url())
    const limitParam = requestUrl.searchParams.get('limit')
    const offsetParam = requestUrl.searchParams.get('offset')

    if (limitParam !== null || offsetParam !== null) {
      const limit = Number(limitParam ?? 24)
      const offset = Number(offsetParam ?? 0)
      requestedOffsets.push(offset)
      await fulfillTaskPage(route, taskList, limit, offset)
      return
    }

    await route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({ tasks: taskList }),
    })
  })
}

async function fulfillTaskPage(route: Route, taskList: MockTask[], limit: number, offset: number) {
  await route.fulfill({
    contentType: 'application/json',
    body: JSON.stringify({
      tasks: taskList.slice(offset, offset + limit),
      total: taskList.length,
      limit,
      offset,
      hasMore: offset + limit < taskList.length,
    }),
  })
}

function taskImage(color: string) {
  const escapedColor = encodeURIComponent(color)
  return `data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 400 300%22%3E%3Crect width=%22400%22 height=%22300%22 fill=%22${escapedColor}%22/%3E%3C/svg%3E`
}
