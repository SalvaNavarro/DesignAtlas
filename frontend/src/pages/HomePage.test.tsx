import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fetchTaskCategories, fetchTaskPage } from '../api/tasks'
import { HomePage } from './HomePage'
import type { TaskCard, TaskPageResponse } from '../types/task'

vi.mock('../api/tasks', () => ({
  fetchTaskCategories: vi.fn(),
  fetchTaskPage: vi.fn(),
}))

vi.mock('../navigation', () => ({
  handleInternalNavigation: () => () => undefined,
}))

describe('HomePage', () => {
  beforeEach(() => {
    window.history.replaceState(null, '', '/')
    vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
    vi.mocked(fetchTaskCategories).mockReset()
    vi.mocked(fetchTaskCategories).mockResolvedValue([])
    vi.mocked(fetchTaskPage).mockReset()
    intersectionObservers.length = 0
    vi.stubGlobal('IntersectionObserver', MockIntersectionObserver)
  })

  it('renders Latest Work as the first Home Work Grid card before loaded tasks', async () => {
    vi.mocked(fetchTaskPage).mockResolvedValue(taskPage({
      tasks: [taskCard({ name: 'Multipurpose Structures', projectId: '0888', taskNo: 5 })],
      total: 1,
      hasMore: false,
    }))

    render(<HomePage />)

    expect(await screen.findByRole('heading', { name: 'Multipurpose Structures' })).toBeTruthy()
    const grid = screen.getByRole('region', { name: 'Home Work Grid' })
    const banner = screen.getByRole('banner')

    expect(within(banner).queryByRole('heading', { name: 'Latest Work' })).toBeNull()

    const firstCard = grid.querySelector('article')
    expect(firstCard).not.toBeNull()
    const latestWorkHeading = within(firstCard!).getByRole('heading', { name: 'Latest Work', level: 1 })
    expect(screen.getAllByRole('heading', { name: 'Latest Work' })).toEqual([latestWorkHeading])
    expect(within(grid).getByRole('heading', { name: 'Multipurpose Structures' })).toBeTruthy()
    expect(fetchTaskPage).toHaveBeenCalledWith({ limit: 24, offset: 0 }, expect.any(AbortSignal))
  })

  it('reloads the Home Work Grid when a category is selected', async () => {
    vi.mocked(fetchTaskCategories).mockResolvedValue([
      { categoryId: 1, name: 'Knowledge' },
      { categoryId: 2, name: 'Research' },
    ])
    vi.mocked(fetchTaskPage)
      .mockResolvedValueOnce(taskPage({
        tasks: [taskCard({ name: 'Knowledge Task', projectId: '0888', taskNo: 1 })],
        total: 1,
        hasMore: false,
      }))
      .mockResolvedValueOnce(taskPage({
        tasks: [taskCard({ name: 'Research Task', projectId: '0888', taskNo: 2, categoryId: 2, categoryName: 'Research' })],
        total: 1,
        hasMore: false,
      }))

    render(<HomePage />)

    expect(await screen.findByRole('heading', { name: 'Knowledge Task' })).toBeTruthy()

    await userEvent.selectOptions(await screen.findByLabelText('Category'), '2')

    expect(await screen.findByRole('heading', { name: 'Research Task' })).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'Knowledge Task' })).toBeNull()
    expect(fetchTaskPage).toHaveBeenNthCalledWith(2, { limit: 24, offset: 0, categoryId: 2 }, expect.any(AbortSignal))
  })

  it('renders loading skeletons inside the Home Work Grid', async () => {
    vi.mocked(fetchTaskPage).mockReturnValue(new Promise(() => undefined))

    render(<HomePage />)

    const grid = await screen.findByRole('region', { name: 'Home Work Grid' })
    const firstCard = grid.querySelector('article')
    expect(firstCard).not.toBeNull()

    expect(within(firstCard!).getByRole('heading', { name: 'Latest Work', level: 1 })).toBeTruthy()
    expect(within(grid).getByLabelText('Loading tasks')).toBeTruthy()
    expect(document.querySelector('.home-page__state')).toBeNull()
  })

  it('renders the empty state as a Home Work Grid card', async () => {
    vi.mocked(fetchTaskPage).mockResolvedValue(taskPage({ tasks: [], total: 0, hasMore: false }))

    render(<HomePage />)

    expect(await screen.findByRole('heading', { name: 'Nothing found' })).toBeTruthy()
    const grid = screen.getByRole('region', { name: 'Home Work Grid' })

    expect(within(grid).getByRole('heading', { name: 'Latest Work', level: 1 })).toBeTruthy()
    expect(within(grid).getByRole('heading', { name: 'Nothing found' })).toBeTruthy()
    expect(within(grid).getByText('Projects will appear here once they have been added to the database.')).toBeTruthy()
    expect(document.querySelector('.home-page__state')).toBeNull()
  })

  it('renders the initial error state as a Home Work Grid card and retries loading', async () => {
    vi.mocked(fetchTaskPage)
      .mockRejectedValueOnce(new Error('Could not load task page (500)'))
      .mockResolvedValueOnce(taskPage({
        tasks: [taskCard({ name: 'Recovered Task', projectId: '0888', taskNo: 7 })],
        total: 1,
        hasMore: false,
      }))

    render(<HomePage />)

    expect(await screen.findByRole('heading', { name: 'Projects could not be loaded' })).toBeTruthy()
    const grid = screen.getByRole('region', { name: 'Home Work Grid' })
    expect(within(grid).getByRole('heading', { name: 'Projects could not be loaded' })).toBeTruthy()
    expect(within(grid).getByText('Could not load task page (500)')).toBeTruthy()
    expect(document.querySelector('.home-page__state')).toBeNull()

    await userEvent.click(within(grid).getByRole('button', { name: 'Retry' }))

    await waitFor(() => expect(fetchTaskPage).toHaveBeenCalledTimes(2))
    expect(await screen.findByRole('heading', { name: 'Recovered Task' })).toBeTruthy()
  })

  it('appends real Task Pages when the Home Work Grid sentinel intersects', async () => {
    vi.mocked(fetchTaskPage)
      .mockResolvedValueOnce(taskPage({
        tasks: [
          taskCard({ name: 'Task One', projectId: '0888', taskNo: 1 }),
          taskCard({ name: 'Task Two', projectId: '0888', taskNo: 2 }),
        ],
        total: 4,
        limit: 2,
        hasMore: true,
      }))
      .mockResolvedValueOnce(taskPage({
        tasks: [
          taskCard({ name: 'Task Three', projectId: '0888', taskNo: 3 }),
          taskCard({ name: 'Task Four', projectId: '0888', taskNo: 4 }),
        ],
        total: 4,
        limit: 2,
        offset: 2,
        hasMore: false,
      }))

    render(<HomePage />)

    expect(await screen.findByRole('heading', { name: 'Task Two' })).toBeTruthy()
    expect(screen.getAllByRole('heading', { name: /^Task/ })).toHaveLength(2)

    triggerLastIntersection()

    expect(await screen.findByRole('heading', { name: 'Task Four' })).toBeTruthy()
    expect(screen.getAllByRole('heading', { name: /^Task/ })).toHaveLength(4)
    expect(screen.queryByRole('heading', { name: 'Task One' })).toBeTruthy()
    expect(fetchTaskPage).toHaveBeenNthCalledWith(2, { limit: 24, offset: 2 }, expect.any(AbortSignal))
  })

  it('ignores duplicate sentinel callbacks while a Task Page is already loading', async () => {
    let resolveNextPage: (page: TaskPageResponse) => void = () => undefined
    vi.mocked(fetchTaskPage)
      .mockResolvedValueOnce(taskPage({
        tasks: [taskCard({ name: 'Task One', projectId: '0888', taskNo: 1 })],
        total: 3,
        limit: 1,
        hasMore: true,
      }))
      .mockReturnValueOnce(new Promise((resolve) => {
        resolveNextPage = resolve
      }))

    render(<HomePage />)

    expect(await screen.findByRole('heading', { name: 'Task One' })).toBeTruthy()

    triggerLastIntersection()
    triggerLastIntersection()
    expect(fetchTaskPage).toHaveBeenCalledTimes(2)
    expect(await screen.findByLabelText('Loading more tasks')).toBeTruthy()

    resolveNextPage(taskPage({
      tasks: [taskCard({ name: 'Task Two', projectId: '0888', taskNo: 2 })],
      total: 3,
      limit: 1,
      offset: 1,
      hasMore: true,
    }))

    expect(await screen.findByRole('heading', { name: 'Task Two' })).toBeTruthy()
    expect(fetchTaskPage).toHaveBeenCalledTimes(2)
  })

  it('stops loading and announces when the final Task Page has loaded', async () => {
    vi.mocked(fetchTaskPage).mockResolvedValue(taskPage({
      tasks: [taskCard({ name: 'Only Task', projectId: '0888', taskNo: 1 })],
      total: 1,
      hasMore: false,
    }))

    render(<HomePage />)

    expect(await screen.findByRole('heading', { name: 'Only Task' })).toBeTruthy()
    expect(screen.getByRole('status').textContent).toBe('All work loaded.')
    expect(intersectionObservers).toHaveLength(0)
  })

  it('keeps existing cards visible and retries after a later Task Page fails', async () => {
    vi.mocked(fetchTaskPage)
      .mockResolvedValueOnce(taskPage({
        tasks: [taskCard({ name: 'Task One', projectId: '0888', taskNo: 1 })],
        total: 2,
        limit: 1,
        hasMore: true,
      }))
      .mockRejectedValueOnce(new Error('Could not load task page (500)'))
      .mockResolvedValueOnce(taskPage({
        tasks: [taskCard({ name: 'Task Two', projectId: '0888', taskNo: 2 })],
        total: 2,
        limit: 1,
        offset: 1,
        hasMore: false,
      }))

    render(<HomePage />)

    expect(await screen.findByRole('heading', { name: 'Task One' })).toBeTruthy()
    triggerLastIntersection()

    expect(await screen.findByRole('heading', { name: 'More work could not be loaded' })).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Task One' })).toBeTruthy()

    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByRole('heading', { name: 'Task Two' })).toBeTruthy()
    expect(fetchTaskPage).toHaveBeenCalledTimes(3)
  })

  it('caps rendered Home Work Grid cards and does not fetch beyond the cap', async () => {
    vi.mocked(fetchTaskPage)
      .mockResolvedValueOnce(taskPage({
        tasks: Array.from({ length: 96 }, (_, index) => taskCard({ name: `Task ${index + 1}`, projectId: '0888', taskNo: index + 1 })),
        total: 140,
        limit: 96,
        hasMore: true,
      }))
      .mockResolvedValueOnce(taskPage({
        tasks: Array.from({ length: 24 }, (_, index) => taskCard({ name: `Task ${index + 97}`, projectId: '0888', taskNo: index + 97 })),
        total: 140,
        limit: 24,
        offset: 96,
        hasMore: true,
      }))

    render(<HomePage />)

    expect(await screen.findByRole('heading', { name: 'Task 96' })).toBeTruthy()

    triggerLastIntersection()

    expect(await screen.findByRole('heading', { name: 'Task 120' })).toBeTruthy()
    expect(screen.getAllByRole('heading', { name: /^Task \d+$/ })).toHaveLength(120)

    triggerLastIntersection()
    await waitFor(() => expect(fetchTaskPage).toHaveBeenCalledTimes(2))
    expect(screen.getByRole('status').textContent).toBe('Showing the first 120 Tasks.')
  })

  it('shows a visible Load more fallback when IntersectionObserver is unavailable', async () => {
    vi.stubGlobal('IntersectionObserver', undefined)
    vi.mocked(fetchTaskPage)
      .mockResolvedValueOnce(taskPage({
        tasks: [taskCard({ name: 'Task One', projectId: '0888', taskNo: 1 })],
        total: 2,
        limit: 1,
        hasMore: true,
      }))
      .mockResolvedValueOnce(taskPage({
        tasks: [taskCard({ name: 'Task Two', projectId: '0888', taskNo: 2 })],
        total: 2,
        limit: 1,
        offset: 1,
        hasMore: false,
      }))

    render(<HomePage />)

    expect(await screen.findByRole('heading', { name: 'Task One' })).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: 'Load more' }))

    expect(await screen.findByRole('heading', { name: 'Task Two' })).toBeTruthy()
    expect(fetchTaskPage).toHaveBeenNthCalledWith(2, { limit: 24, offset: 1 }, expect.any(AbortSignal))
  })

  it('renders editorial task cards with metadata and preserved link behaviour', async () => {
    vi.mocked(fetchTaskPage).mockResolvedValue(taskPage({
      tasks: [
        taskCard({
          name: 'Local Task',
          projectId: '0888',
          projectName: 'Design Atlas',
          taskNo: 5,
          taskYear: 2026,
          thumbnailUrl: '/assets/local.webp',
        }),
        taskCard({
          name: 'External Task',
          projectId: '0999',
          taskNo: 2,
          hasLocalContent: false,
          link: 'https://example.com/task',
          projectName: 'External Project',
          taskYear: 2025,
        }),
        taskCard({
          name: 'Unavailable Task',
          projectId: '0777',
          taskNo: 3,
          hasLocalContent: false,
          projectName: 'Archive',
          taskYear: 2024,
        }),
      ],
      total: 3,
      hasMore: false,
    }))

    render(<HomePage />)

    expect(await screen.findByText('Design Atlas')).toBeTruthy()
    const grid = screen.getByRole('region', { name: 'Home Work Grid' })

    expect(within(grid).getByText('Design Atlas')).toBeTruthy()
    expect(within(grid).getByText('External Project')).toBeTruthy()
    expect(within(grid).queryByText('Task 5')).toBeNull()

    const localLink = within(grid).getByRole('link', { name: /Local Task/ })
    expect(localLink.getAttribute('href')).toBe('/tasks/0888/5')

    const externalLink = within(grid).getByRole('link', { name: /External Task/ })
    expect(externalLink.getAttribute('href')).toBe('https://example.com/task')
    expect(externalLink.getAttribute('target')).toBe('_blank')

    expect(within(grid).queryByRole('link', { name: /Unavailable Task/ })).toBeNull()
    const unavailableCard = within(grid)
      .getAllByLabelText('Unavailable Task')
      .find((element) => element.getAttribute('aria-disabled') === 'true')
    expect(unavailableCard).toBeTruthy()
  })
})

function taskPage(overrides: Partial<TaskPageResponse> = {}): TaskPageResponse {
  return {
    tasks: [],
    total: 0,
    limit: 24,
    offset: 0,
    hasMore: false,
    ...overrides,
  }
}

function taskCard(overrides: Partial<TaskCard> = {}): TaskCard {
  return {
    projectId: '0000',
    taskNo: 1,
    taskYear: 2026,
    name: 'Task',
    thumbnailUrl: null,
    link: null,
    hasLocalContent: true,
    projectName: 'Design Atlas',
    ...overrides,
  }
}

const intersectionObservers: MockIntersectionObserver[] = []

class MockIntersectionObserver implements IntersectionObserver {
  readonly root = null
  readonly rootMargin = ''
  readonly scrollMargin = ''
  readonly thresholds = []
  private readonly callback: IntersectionObserverCallback
  private observedElement: Element | null = null

  constructor(callback: IntersectionObserverCallback) {
    this.callback = callback
    intersectionObservers.push(this)
  }

  disconnect = vi.fn()
  observe = vi.fn((element: Element) => {
    this.observedElement = element
  })
  takeRecords = vi.fn(() => [])
  unobserve = vi.fn()

  trigger(isIntersecting = true) {
    if (!this.observedElement) return
    this.callback([{ isIntersecting, target: this.observedElement } as IntersectionObserverEntry], this)
  }
}

function triggerLastIntersection() {
  const observer = intersectionObservers.at(-1)
  if (!observer) throw new Error('No IntersectionObserver was created.')
  observer.trigger()
}
