import { expect, test } from '@playwright/test'

test('adding a text block keeps the loader page usable', async ({ page }) => {
  const pageErrors: Error[] = []
  page.on('pageerror', (error) => pageErrors.push(error))

  await page.route('**/api/loader/options', async (route) => {
    await route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({
        projects: [{ projectId: '0888', name: 'Design Atlas', year: 2026, confidential: true }],
        categories: [{ categoryId: 1, name: 'Knowledge' }],
        visibility: [{ visibilityId: 1, name: 'Internal' }],
        users: [{ userId: 1, name: 'Sam', surname: 'Navarro', portrait: 'sam.webp' }],
      }),
    })
  })

  await page.goto('/loader')
  await page.getByLabel('Password').fill('atlas-demo')
  await page.getByRole('button', { name: 'Unlock loader' }).click()

  await expect(page.getByRole('heading', { name: 'Content loader' })).toBeVisible()
  await page.getByRole('button', { name: /Create new/ }).click()
  await page.getByLabel('Content blocks').selectOption('single-text')
  await page.getByRole('button', { name: 'Add block' }).click()
  await page.getByLabel('Text 1').fill('Hello from Playwright')

  await expect(page.getByRole('heading', { name: 'Content loader' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Block 1: Text only' })).toBeVisible()
  await expect(page.getByLabel('Text 1')).toHaveValue('Hello from Playwright')
  expect(pageErrors).toEqual([])
})
