import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, it, vi } from 'vitest'
import App from '../App'

vi.mock('../api/tasks', () => ({
  fetchTaskCategories: vi.fn(async () => [{ categoryId: 2, name: 'Research' }]),
  fetchTaskPage: vi.fn(async () => ({ tasks: [], total: 0, offset: 0, limit: 24, hasMore: false })),
  fetchTasks: vi.fn(async () => []),
}))

beforeEach(() => {
  window.history.replaceState(null, '', '/')
  vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
  vi.stubGlobal('IntersectionObserver', undefined)
})

async function travel(direction: 'back' | 'forward') {
  await act(async () => {
    const changed = new Promise<void>(resolve => window.addEventListener('popstate', () => resolve(), { once: true }))
    window.history[direction]()
    await changed
  })
}

it('replays category and chat selections through browser Back and Forward', async () => {
  render(<App />)
  await screen.findByRole('option', { name: 'Research' })
  await userEvent.selectOptions(screen.getByLabelText('Category'), '2')
  expect(window.location.search).toBe('?category=2')
  await userEvent.click(screen.getByRole('button', { name: 'Chat with the data BETA' }))
  expect(window.location.search).toBe('?category=2&view=chat')
  await travel('back')
  expect((screen.getByLabelText('Category') as HTMLSelectElement).value).toBe('2')
  await travel('back')
  expect((screen.getByLabelText('Category') as HTMLSelectElement).value).toBe('')
  await travel('forward')
  expect((screen.getByLabelText('Category') as HTMLSelectElement).value).toBe('2')
  await travel('forward')
  expect(screen.getByRole('button', { name: 'Back' })).toBeTruthy()
})

it('uses history for chat Back and keeps the conversation draft and browsing scroll', async () => {
  render(<App />)
  await screen.findByRole('option', { name: 'Research' })
  vi.spyOn(window, 'scrollY', 'get').mockReturnValue(450)
  await userEvent.click(screen.getByRole('button', { name: 'Chat with the data BETA' }))
  await userEvent.type(screen.getByLabelText('Question'), 'Saved question')
  await userEvent.click(screen.getByRole('button', { name: 'Back' }))
  await screen.findByLabelText('Category')
  expect(window.location.search).toBe('')
  expect(window.scrollTo).toHaveBeenLastCalledWith(0, 450)
  await travel('forward')
  expect((screen.getByLabelText('Question') as HTMLTextAreaElement).value).toBe('Saved question')
})

it('restores a direct chat URL and returns to its category without leaving the page', async () => {
  window.history.replaceState(null, '', '/?category=2&view=chat')
  const length = window.history.length
  render(<App />)
  await userEvent.click(await screen.findByRole('button', { name: 'Back' }))
  await screen.findByRole('option', { name: 'Research' })
  expect((screen.getByLabelText('Category') as HTMLSelectElement).value).toBe('2')
  expect(window.location.search).toBe('?category=2')
  expect(window.history.length).toBe(length)
})

it('restores the category after a remount and records returning to All categories', async () => {
  window.history.replaceState(null, '', '/?category=2')
  const first = render(<App />)
  await screen.findByRole('option', { name: 'Research' })
  expect((screen.getByLabelText('Category') as HTMLSelectElement).value).toBe('2')
  first.unmount()
  render(<App />)
  await screen.findByRole('option', { name: 'Research' })
  await userEvent.selectOptions(screen.getByLabelText('Category'), '')
  await waitFor(() => expect(window.location.search).toBe(''))
  await travel('back')
  expect((screen.getByLabelText('Category') as HTMLSelectElement).value).toBe('2')
})
