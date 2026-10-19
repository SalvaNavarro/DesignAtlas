import { describe, expect, it, vi } from 'vitest'
import { fetchTaskCategories, fetchTaskPage, fetchTasks } from './tasks'

const taskCard = {
  projectId: '0888',
  taskNo: 1,
  taskYear: 2026,
  name: 'Multipurpose Structures',
  thumbnailUrl: '/assets/0888/thumbnail.webp',
  link: null,
  hasLocalContent: true,
  projectName: 'Design Atlas',
}

describe('fetchTasks', () => {
  it('keeps requesting the full unpaginated task list', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ tasks: [taskCard] }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await fetchTasks()

    expect(result).toEqual([taskCard])
    expect(fetchMock).toHaveBeenCalledWith('/api/tasks', {
      headers: {
        Accept: 'application/json',
      },
      signal: undefined,
    })
  })
})

describe('fetchTaskPage', () => {
  it('requests and parses a paginated Task Page', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      tasks: [taskCard],
      total: 3,
      limit: 24,
      offset: 0,
      hasMore: true,
    }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await fetchTaskPage({ limit: 24, offset: 0 })

    expect(result).toEqual({
      tasks: [taskCard],
      total: 3,
      limit: 24,
      offset: 0,
      hasMore: true,
    })
    expect(fetchMock).toHaveBeenCalledWith('/api/tasks?limit=24&offset=0', {
      headers: {
        Accept: 'application/json',
      },
      signal: undefined,
    })
  })

  it('adds the selected category to Task Page requests', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      tasks: [taskCard],
      total: 1,
      limit: 24,
      offset: 0,
      hasMore: false,
    }))
    vi.stubGlobal('fetch', fetchMock)

    await fetchTaskPage({ limit: 24, offset: 0, categoryId: 2 })

    expect(fetchMock).toHaveBeenCalledWith('/api/tasks?limit=24&offset=0&category_id=2', {
      headers: {
        Accept: 'application/json',
      },
      signal: undefined,
    })
  })
  it('passes an AbortSignal through to the Task Page request', async () => {
    const controller = new AbortController()
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      tasks: [],
      total: 0,
      limit: 12,
      offset: 12,
      hasMore: false,
    }))
    vi.stubGlobal('fetch', fetchMock)

    await fetchTaskPage({ limit: 12, offset: 12 }, controller.signal)

    expect(fetchMock).toHaveBeenCalledWith('/api/tasks?limit=12&offset=12', {
      headers: {
        Accept: 'application/json',
      },
      signal: controller.signal,
    })
  })

  it('throws a status-aware error when the Task Page request fails', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ error: 'validation_error' }, 400)))

    await expect(fetchTaskPage({ limit: 24, offset: 0 })).rejects.toThrow('Could not load task page (400)')
  })

  it('throws when the Task Page response is malformed', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ tasks: [], total: 1, limit: 24, offset: 0 })))

    await expect(fetchTaskPage({ limit: 24, offset: 0 })).rejects.toThrow('The task page response was not in the expected format.')
  })
})

describe('fetchTaskCategories', () => {
  it('requests and parses public task categories', async () => {
    const categories = [
      { categoryId: 1, name: 'Knowledge' },
      { categoryId: 2, name: 'Research' },
    ]
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ categories }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await fetchTaskCategories()

    expect(result).toEqual(categories)
    expect(fetchMock).toHaveBeenCalledWith('/api/categories', {
      headers: {
        Accept: 'application/json',
      },
      signal: undefined,
    })
  })

  it('throws when the categories response is malformed', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ categories: null })))

    await expect(fetchTaskCategories()).rejects.toThrow('The categories response was not in the expected format.')
  })
})
function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}