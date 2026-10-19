import { expect, test, type Page } from '@playwright/test'

const tasks = Array.from({ length: 48 }, (_, index) => ({
  projectId: 'P1', taskNo: index + 1, name: 'Work ' + (index + 1), projectName: 'Research',
  categoryId: index % 2 ? 2 : 1, hasLocalContent: true,
  thumbnailUrl: 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300"><rect width="400" height="300" fill="#526c61"/></svg>'),
}))
const citation = { project_id: 'P1', task_no: 40, task_name: 'Work 40', project_name: 'Research', chunk_id: 'one', content_type: 'text', source_uri: '', score: 1, snippet: 'Lightweight assemblies', source: 'azure_search' }
const answer = { answer: 'An answer with evidence [1].', citations: [citation], project_ids: ['P1'], generation: { status: 'generated', reason: null, citation_numbers: [1] } }

async function mockHome(page: Page) {
  await page.route('**/api/categories', route => route.fulfill({ json: { categories: [{ categoryId: 2, name: 'Research' }] } }))
  await page.route('**/api/tasks?*', route => {
    const url = new URL(route.request().url())
    const offset = Number(url.searchParams.get('offset'))
    const limit = Number(url.searchParams.get('limit'))
    const list = url.searchParams.has('category_id') ? tasks.filter(task => task.categoryId === 2) : tasks
    return route.fulfill({ json: { tasks: list.slice(offset, offset + limit), offset, limit, total: list.length, hasMore: offset + limit < list.length } })
  })
  await page.route('**/api/tasks', route => route.fulfill({ json: { tasks } }))
  await page.route('**/api/rag', route => route.fulfill({ json: answer }))
}

for (const width of [1920, 1440, 1101, 1100, 761]) {
  test('matches homepage card geometry and row gaps at ' + width + 'px', async ({ page }) => {
    await mockHome(page)
    await page.setViewportSize({ width, height: 1000 })
    await page.goto('/')
    await expect(page.getByRole('heading', { name: 'Work 1', exact: true })).toBeVisible()
    const home = await page.locator('.home-work-card').first().boundingBox()
    const intro = await page.locator('.home-work-grid__work-card').boundingBox()
    expect(Math.abs(home!.height - intro!.height)).toBeLessThan(1)
    const geometry = await page.locator('.home-work-card').evaluateAll(cards => cards.map(card => {
      const box = card.getBoundingClientRect()
      return { top: box.top, bottom: box.bottom }
    }))
    const nextRow = geometry.find(card => card.top > geometry[0].top)!
    expect(nextRow.top - geometry[0].bottom).toBeCloseTo(8, 0)
    for (const control of [page.getByRole('heading', { name: 'Latest Work' }), page.getByLabel('Category'), page.getByRole('button', { name: 'Chat with the data' })]) {
      const box = await control.boundingBox()
      expect(box!.y).toBeGreaterThanOrEqual(intro!.y)
      expect(box!.y + box!.height).toBeLessThanOrEqual(intro!.y + intro!.height + 1)
    }
    await page.getByRole('button', { name: 'Chat with the data' }).click()
    await expect(page.getByRole('heading', { name: 'Work 1', exact: true })).toBeVisible()
    const chatCard = await page.locator('.home-chat-results .home-work-card').first().boundingBox()
    for (const key of ['x', 'y', 'width', 'height'] as const) expect(Math.abs(home![key] - chatCard![key])).toBeLessThan(1)
    const chatBox = await page.getByRole('region', { name: 'Home Chat', exact: true }).boundingBox()
    await page.getByRole('region', { name: 'Work results' }).evaluate(element => { element.scrollTop = element.scrollHeight })
    await expect(page.locator('.home-chat-results .home-work-card')).toHaveCount(48)
    expect(await page.getByRole('region', { name: 'Home Chat', exact: true }).boundingBox()).toEqual(chatBox)
  })
}

test('restores category, loaded cards and scroll after Back', async ({ page }) => {
  await mockHome(page)
  await page.goto('/')
  await page.getByLabel('Category').selectOption('2')
  await expect(page.getByRole('heading', { name: 'Work 2', exact: true })).toBeVisible()
  const before = await page.locator('.home-work-card__title').allTextContents()
  await page.evaluate(() => window.scrollTo(0, 250))
  const scroll = await page.evaluate(() => window.scrollY)
  // Invoke the entry without Playwright scrolling it into view first.
  await page.getByRole('button', { name: 'Chat with the data' }).evaluate(element => (element as HTMLButtonElement).click())
  await page.getByRole('button', { name: 'Back', exact: true }).click()
  await expect(page.getByLabel('Category')).toHaveValue('2')
  expect(await page.locator('.home-work-card__title').allTextContents()).toEqual(before)
  expect(await page.evaluate(() => window.scrollY)).toBe(scroll)
})

test('opens off-page matches and citations in new tabs without shifting results', async ({ page, context }) => {
  await mockHome(page)
  await page.goto('/')
  await page.getByRole('button', { name: 'Chat with the data' }).click()
  await expect(page.locator('.home-chat-results .home-work-card').first()).toBeVisible()
  const top = (await page.locator('.home-chat-results .home-work-card').first().boundingBox())!.y
  await page.getByLabel('Question', { exact: true }).fill('Lightweight habitats')
  await page.getByLabel('Question', { exact: true }).press('Enter')
  await expect(page.getByText('End of results · 1 Tasks')).toBeVisible()
  expect((await page.locator('.home-chat-results .home-work-card').first().boundingBox())!.y).toBe(top)
  for (const link of [page.getByRole('link', { name: 'Work 40 (opens in a new tab)', exact: true }), page.getByRole('link', { name: /Citation 1:.*opens in a new tab/ })]) {
    const opened = context.waitForEvent('page')
    await link.click()
    const tab = await opened
    await expect(tab).toHaveURL(/\/tasks\/P1\/40(?:#|$)/)
    await tab.close()
    await expect(page.getByText('Retrieved Excerpts')).toBeVisible()
  }
  await expect(page.getByRole('heading', { name: /Discover|All work|Search results/ })).toHaveCount(0)
})

for (const width of [320, 390, 760]) {
  test('mobile tabs preserve the answer and reset predictably at ' + width + 'px', async ({ page }) => {
    await mockHome(page)
    await page.setViewportSize({ width, height: 844 })
    await page.goto('/')
    await page.getByRole('button', { name: 'Chat with the data' }).click()
    await page.getByLabel('Question', { exact: true }).fill('Mobile habitats')
    await page.getByLabel('Question', { exact: true }).press('Enter')
    await expect(page.getByRole('tab', { name: 'Results (1)', exact: true })).toBeVisible()
    await expect(page.getByRole('tab', { name: 'Chat', exact: true })).toHaveAttribute('aria-selected', 'true')
    const composer = await page.getByLabel('Question', { exact: true }).boundingBox()
    expect(composer!.y + composer!.height).toBeLessThan(844)
    await page.getByRole('tab', { name: 'Chat', exact: true }).press('ArrowRight')
    await expect(page.getByRole('tab', { name: 'Results (1)', exact: true })).toBeFocused()
    await expect(page.getByRole('button', { name: 'Back', exact: true })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Work 40', exact: true })).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    await page.getByRole('tab', { name: 'Chat', exact: true }).click()
    await page.getByRole('button', { name: 'New chat' }).click()
    await expect(page.getByRole('tab', { name: 'Chat', exact: true })).toHaveAttribute('aria-selected', 'true')
    await expect(page.getByLabel('Question', { exact: true })).toHaveValue('')
    await expect(page.getByText('Retrieved Excerpts')).toHaveCount(0)
    await page.getByRole('tab', { name: /Results/ }).click()
    await page.getByRole('button', { name: 'Back', exact: true }).click()
    await expect(page.getByLabel('Category')).toBeVisible()
  })
}
test('keeps a long conversation keyboard-scrollable with the composer visible', async ({ page }) => {
  await mockHome(page)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await page.getByRole('button', { name: 'Chat with the data' }).click()
  for (let index = 1; index <= 8; index++) {
    await page.getByLabel('Question', { exact: true }).fill('Research question ' + index)
    await page.getByLabel('Question', { exact: true }).press('Enter')
    await expect(page.getByText('Retrieved Excerpts', { exact: true })).toHaveCount(index)
  }
  await page.getByLabel('Question', { exact: true }).fill('Unsent follow-up')
  await page.getByRole('button', { name: 'Back', exact: true }).click()
  await page.getByRole('button', { name: 'Chat with the data' }).click()
  await expect(page.getByText('Retrieved Excerpts', { exact: true })).toHaveCount(8)
  await expect(page.getByLabel('Question', { exact: true })).toHaveValue('Unsent follow-up')
  const messages = page.getByRole('log', { name: 'Conversation' })
  await expect(messages.getByRole('heading', { name: 'Research question 8', exact: true })).toBeInViewport()
  await expect(page.getByLabel('Question', { exact: true })).toBeInViewport()
  await messages.focus()
  await page.keyboard.press('Control+Home')
  await expect.poll(() => messages.evaluate(element => element.scrollTop)).toBe(0)
  await expect(messages.getByRole('heading', { name: 'Research question 1', exact: true })).toBeInViewport()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
})

for (const width of [1440, 390]) {
  test('excerpt cards open and highlight the actual source paragraph at ' + width + 'px', async ({ page, context }, testInfo) => {
    await mockHome(page)
    await page.setViewportSize({ width, height: 900 })
    const excerpt = 'The source paragraph describes lightweight assemblies and their construction. '
    await page.route('**/api/rag', route => route.fulfill({ json: {
      ...answer,
      citations: [
        { ...citation, chunk_id: 'P1_40_12_text_4_0000', snippet: excerpt.repeat(8).trim() },
        { ...citation, chunk_id: 'P1_40_12_text_7_0000', snippet: 'A second excerpt from the same task.', source: 'keyword' },
      ],
    } }))
    await context.route('**/api/tasks/P1/40', async route => {
      await new Promise(resolve => setTimeout(resolve, 100))
      await route.fulfill({ json: {
        projectId: 'P1', taskNo: 40, name: 'Work 40', taskYear: 2026, hasLocalContent: true,
        project: { projectId: 'P1', name: 'Research', year: 2026, confidential: false },
        content: [
          ...Array.from({ length: 10 }, (_, index) => ({ blockNo: index, type: 'single-text', texts: ['Preceding content. '.repeat(30)] })),
          { blockNo: 12, type: 'single-text', texts: [excerpt.repeat(8).trim(), 'A second excerpt from the same task.'], textAnchors: ['rag-block-12-text-4', 'rag-block-12-text-7'] },
        ],
      } })
    })
    await page.goto('/')
    await page.getByRole('button', { name: 'Chat with the data' }).click()
    await page.getByLabel('Question', { exact: true }).fill('Show the source evidence')
    await page.getByLabel('Question', { exact: true }).press('Enter')
    await expect(page.locator('.rag-citation')).toHaveCount(2)
    await expect(page.locator('.rag-citation__excerpt').first()).toHaveText(excerpt.repeat(8).trim())
    expect(await page.locator('.rag-message__summary').evaluate(element => element.getBoundingClientRect().height)).toBe(0)
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await page.getByRole('log', { name: 'Conversation' }).evaluate(element => { element.scrollTop = 0 })
    await page.screenshot({ path: testInfo.outputPath('citation-cards.png') })
    const opened = context.waitForEvent('page')
    await page.getByRole('link', { name: /^Citation 1:/ }).click()
    const source = await opened
    const target = source.locator('#rag-block-12-text-4')
    await expect(target).toBeInViewport()
    await expect(target).toHaveClass(/citation-highlight/)
    expect(await source.evaluate(() => scrollY)).toBeGreaterThan(500)
    await source.screenshot({ path: testInfo.outputPath('citation-destination.png') })
    await expect(target).not.toHaveClass(/citation-highlight/, { timeout: 6000 })
    await source.close()
    await expect(page.locator('.rag-citation')).toHaveCount(2)
  })
}
