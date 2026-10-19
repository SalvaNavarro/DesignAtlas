import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { LoaderPage } from './LoaderPage'
import { LOADER_PASSWORD_STORAGE_KEY, LOADER_PREVIEW_STORAGE_KEY } from '../api/loader'
import type { LoaderOptions } from '../types/loader'

const navigateTo = vi.fn()
const previewWindow = {
  close: vi.fn(),
  location: {
    assign: vi.fn(),
  },
  sessionStorage: {
    setItem: vi.fn(),
  },
} as unknown as Window

vi.mock('../navigation', () => ({
  handleInternalNavigation: () => () => undefined,
  navigateTo: (path: string) => navigateTo(path),
}))

describe('LoaderPage', () => {
  beforeEach(() => {
    navigateTo.mockClear()
    vi.mocked(previewWindow.close).mockClear()
    vi.mocked(previewWindow.location.assign).mockClear()
    vi.mocked(previewWindow.sessionStorage.setItem).mockClear()
    vi.spyOn(window, 'open').mockImplementation(() => previewWindow)
  })

  it('shows the password gate and reports rejected passwords', async () => {
    mockFetch([jsonResponse('/api/loader/options', { error: 'unauthorized' }, 401)])

    render(<LoaderPage />)
    await userEvent.type(screen.getByLabelText('Password'), 'wrong')
    await userEvent.click(screen.getByRole('button', { name: 'Unlock loader' }))

    expect(await screen.findByText('The loader password was not accepted.')).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'Project' })).toBeNull()
  })

  it('presents entry choices and opens create new without saving a draft first', async () => {
    const fetchSpy = mockFetch([jsonResponse('/api/loader/options', loaderOptions())])

    render(<LoaderPage />)
    await unlockToEntry()

    expect(screen.getByRole('button', { name: /Create new/ })).toBeTruthy()
    expect((screen.getByRole('button', { name: /Edit existing/ }) as HTMLButtonElement).disabled).toBe(false)
    expect(screen.getByRole('button', { name: /Open draft/ })).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'Project' })).toBeNull()

    await userEvent.click(screen.getByRole('button', { name: /Create new/ }))

    expect(await screen.findByRole('heading', { name: 'Project' })).toBeTruthy()
    expect(fetchSpy.mock.calls.some(([input]) => requestUrl(input).endsWith('/api/loader/drafts'))).toBe(false)
  })


  it('searches production tasks and opens an edit draft with read-only project context', async () => {
    const fetchSpy = mockFetch([
      jsonResponse('/api/loader/options', loaderOptions()),
      jsonResponse('/api/loader/tasks', {
        tasks: [loaderTask({ projectId: '0888', projectName: 'Design Atlas', taskNo: 0, taskName: 'Atrium Study', taskYear: 2026, thumbnailUrl: '/assets/0888_Design_Atlas/000_Atrium_Study/thumbnail.webp' })],
      }),
      jsonResponse('/api/loader/tasks?query=facade', {
        tasks: [loaderTask({ projectId: '0888', projectName: 'Design Atlas', taskNo: 2, taskName: 'Facade Review', taskYear: 2024 })],
      }),
      jsonResponse('/api/loader/tasks/0888/2/draft', loaderDraft({
        draftId: 20,
        title: 'Edit Facade Review',
        taskName: 'Facade Review',
        intent: 'edit_task',
        sourceProjectId: '0888',
        sourceTaskNo: 2,
        projectContext: { projectId: '0888', name: 'Design Atlas', year: 2026, client: 'Example Client', collaborators: 'Studio', confidential: true },
        productionMedia: true,
      }), 201),
    ])

    render(<LoaderPage />)
    await unlockToEntry()
    await userEvent.click(screen.getByRole('button', { name: /Edit existing/ }))

    expect(await screen.findByRole('heading', { name: 'Edit existing' })).toBeTruthy()
    const atriumTask = screen.getByRole('button', { name: /^Atrium Study/ })
    expect(atriumTask).toBeTruthy()
    expect(atriumTask.querySelector('img')?.getAttribute('src')).toBe('/assets/0888_Design_Atlas/000_Atrium_Study/thumbnail.webp')

    await userEvent.type(screen.getByLabelText('Search production tasks'), 'facade')
    await userEvent.click(screen.getByRole('button', { name: 'Search' }))
    await userEvent.click(await screen.findByRole('button', { name: /^Facade Review/ }))

    expect(await screen.findByRole('heading', { name: 'Project' })).toBeTruthy()
    expect(inputValue('Task name')).toBe('Facade Review')
    const projectContextText = screen.getByLabelText('Project context').textContent ?? ''
    expect(projectContextText).toContain('0888 - Design Atlas')
    expect(projectContextText).toContain('2026 - Example Client')
    expect(projectContextText).toContain('Collaborators: Studio')
    expect(projectContextText).toContain('Confidential: Yes')
    expect(screen.getByText('Existing: thumbnail.webp')).toBeTruthy()
    expect(screen.getByText('Existing: 00a.webp')).toBeTruthy()
    expect((screen.getByLabelText('Mode') as HTMLSelectElement).disabled).toBe(true)
    expect((screen.getByLabelText('Project') as HTMLSelectElement).disabled).toBe(true)

    const urls = fetchSpy.mock.calls.map(([input]) => requestUrl(input))
    expect(urls).toContain('/api/loader/tasks')
    expect(urls).toContain('/api/loader/tasks?query=facade')
    expect(urls).toContain('/api/loader/tasks/0888/2/draft')
  })

  it('soft-deletes a production task after exact name confirmation', async () => {
    const fetchSpy = mockFetch([
      jsonResponse('/api/loader/options', loaderOptions()),
      jsonResponse('/api/loader/tasks', {
        tasks: [loaderTask({ projectId: '0888', projectName: 'Design Atlas', taskNo: 0, taskName: 'Atrium Study', taskYear: 2026 })],
      }),
      jsonResponse('/api/loader/tasks/0888/0', { projectId: '0888', taskNo: 0, deleted: true }),
    ])

    render(<LoaderPage />)
    await unlockToEntry()
    await userEvent.click(screen.getByRole('button', { name: /Edit existing/ }))

    expect(await screen.findByRole('button', { name: /^Atrium Study/ })).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: 'Delete Atrium Study' }))

    expect(screen.getByRole('dialog', { name: 'Delete task' })).toBeTruthy()
    expect((screen.getByRole('button', { name: 'Delete task' }) as HTMLButtonElement).disabled).toBe(true)

    await userEvent.type(screen.getByLabelText('Type the task name to confirm'), 'Atrium')
    expect((screen.getByRole('button', { name: 'Delete task' }) as HTMLButtonElement).disabled).toBe(true)

    await userEvent.clear(screen.getByLabelText('Type the task name to confirm'))
    await userEvent.type(screen.getByLabelText('Type the task name to confirm'), 'Atrium Study')
    await userEvent.click(screen.getByRole('button', { name: 'Delete task' }))

    expect(await screen.findByText('Task deleted.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /^Atrium Study/ })).toBeNull()
    expect(screen.queryByRole('dialog', { name: 'Delete task' })).toBeNull()

    const deleteCall = fetchSpy.mock.calls.find(([input, init]) => requestUrl(input).endsWith('/api/loader/tasks/0888/0') && init?.method === 'DELETE')
    expect(deleteCall?.[1]?.body).toBe(JSON.stringify({ confirmationName: 'Atrium Study' }))
  })

  it('lists active drafts and hydrates the form from a selected draft', async () => {
    mockFetch([
      jsonResponse('/api/loader/options', loaderOptions()),
      jsonResponse('/api/loader/drafts', {
        drafts: [
          {
            draftId: 7,
            status: 'active',
            intent: 'create_task',
            title: 'Atrium draft',
            payload: {
              projectMode: 'existing',
              projectSelect: '0888',
              taskName: 'Saved task',
              taskYear: '2026',
              visibilityId: '1',
              categoryId: '1',
              enableRag: true,
              selectedPeople: [1],
              contentType: 'upload_new',
              blocks: [
                {
                  id: 'block-1',
                  type: 'single-text',
                  texts: ['Saved draft text'],
                  images: [],
                  videos: [],
                },
              ],
            },
            sourceProjectId: null,
            sourceTaskNo: null,
            publishedProjectId: null,
            publishedTaskNo: null,
            createdAt: '2026-09-16T10:00:00Z',
            updatedAt: '2026-09-16T12:30:00Z',
          },
        ],
      }),
    ])

    render(<LoaderPage />)
    await unlockToEntry()
    await userEvent.click(screen.getByRole('button', { name: /Open draft/ }))

    expect(await screen.findByText('Atrium draft')).toBeTruthy()
    expect(screen.getByText('Create task - Project 0888')).toBeTruthy()
    expect(screen.getByText('active')).toBeTruthy()

    await userEvent.click(screen.getByRole('button', { name: /Atrium draft/ }))

    expect(await screen.findByRole('heading', { name: 'Project' })).toBeTruthy()
    expect(inputValue('Task name')).toBe('Saved task')
    expect(inputValue('Task year')).toBe('2026')
    expect((screen.getByLabelText('Add to RAG') as HTMLInputElement).checked).toBe(true)
    expect(screen.getByRole('heading', { name: 'Block 1: Text only' })).toBeTruthy()
    expect(inputValue('Text 1')).toBe('Saved draft text')
  })

  it('loads options, applies defaults, and can lock back to the gate', async () => {
    mockFetch([jsonResponse('/api/loader/options', loaderOptions())])

    render(<LoaderPage />)
    await unlock()

    expect(await screen.findByRole('heading', { name: 'Project' })).toBeTruthy()
    expect(inputValue('Project')).toBe('0888')
    expect(inputValue('Visibility')).toBe('1')
    expect(inputValue('Category')).toBe('1')
    expect(screen.getByLabelText('Add to RAG')).toBeTruthy()

    await userEvent.click(screen.getByRole('button', { name: 'Lock' }))

    expect(screen.getByLabelText('Password')).toBeTruthy()
    expect(sessionStorage.getItem(LOADER_PASSWORD_STORAGE_KEY)).toBeNull()
  })

  it('switches project and content modes while preserving expected fields', async () => {
    mockFetch([jsonResponse('/api/loader/options', loaderOptions())])

    render(<LoaderPage />)
    await unlock()

    await userEvent.selectOptions(screen.getByLabelText('Mode'), 'new')
    expect(screen.getByLabelText('Project code')).toBeTruthy()
    expect(inputValue('Confidential')).toBe('true')

    await userEvent.selectOptions(screen.getByLabelText('Content type'), 'link_page')
    expect(screen.getByLabelText('External link')).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'Content blocks' })).toBeNull()

    await userEvent.selectOptions(screen.getByLabelText('Content type'), 'upload_new')
    expect(screen.getByRole('heading', { name: 'Content blocks' })).toBeTruthy()
  })

  it('adds a text block without blanking the page', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    mockFetch([jsonResponse('/api/loader/options', loaderOptions())])

    render(<LoaderPage />)
    await unlock()

    await userEvent.selectOptions(screen.getByLabelText('Content blocks'), 'single-text')
    await userEvent.click(screen.getByRole('button', { name: 'Add block' }))
    await userEvent.type(screen.getByLabelText('Text 1'), 'Hello world')

    expect(screen.getByText('Content loader')).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Block 1: Text only' })).toBeTruthy()
    expect(inputValue('Text 1')).toBe('Hello world')
    expect(consoleError).not.toHaveBeenCalled()
  })

  it('adds a text block when crypto.randomUUID is unavailable', async () => {
    withoutRandomUUID()
    mockFetch([jsonResponse('/api/loader/options', loaderOptions())])

    render(<LoaderPage />)
    await unlock()

    await userEvent.selectOptions(screen.getByLabelText('Content blocks'), 'single-text')
    await userEvent.click(screen.getByRole('button', { name: 'Add block' }))
    await userEvent.type(screen.getByLabelText('Text 1'), 'Fallback ID text')

    expect(screen.getByRole('heading', { name: 'Block 1: Text only' })).toBeTruthy()
    expect(inputValue('Text 1')).toBe('Fallback ID text')
  })

  it('can add, reorder, and remove blocks', async () => {
    mockFetch([jsonResponse('/api/loader/options', loaderOptions())])

    render(<LoaderPage />)
    await unlock()

    await userEvent.selectOptions(screen.getByLabelText('Content blocks'), 'single-text')
    await userEvent.click(screen.getByRole('button', { name: 'Add block' }))
    await userEvent.selectOptions(screen.getByLabelText('Content blocks'), 'single-image')
    await userEvent.click(screen.getByRole('button', { name: 'Add block' }))

    const secondBlock = screen.getByRole('heading', { name: 'Block 2: Single image' }).closest('article')
    expect(secondBlock).not.toBeNull()
    await userEvent.click(within(secondBlock!).getByRole('button', { name: 'Up' }))

    expect(screen.getByRole('heading', { name: 'Block 1: Single image' })).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Block 2: Text only' })).toBeTruthy()

    const firstBlock = screen.getByRole('heading', { name: 'Block 1: Single image' }).closest('article')
    expect(firstBlock).not.toBeNull()
    await userEvent.click(within(firstBlock!).getByRole('button', { name: 'Remove' }))

    expect(screen.queryByRole('heading', { name: /Single image/ })).toBeNull()
    expect(screen.getByRole('heading', { name: 'Block 1: Text only' })).toBeTruthy()
  })

  it('selects, filters, and removes team members', async () => {
    mockFetch([jsonResponse('/api/loader/options', loaderOptions())])

    render(<LoaderPage />)
    await unlock()

    await userEvent.type(screen.getByLabelText('Team members'), 'sam')
    await userEvent.click(screen.getByRole('button', { name: 'Sam Navarro' }))

    expect(screen.getByText('Selected members')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Sam Navarro' })).toBeNull()

    await userEvent.click(screen.getByRole('button', { name: 'Remove Sam Navarro' }))

    expect(screen.queryByText('Selected members')).toBeNull()
  })

  it('marks form changes as dirty and saves the same draft on later saves', async () => {
    const fetchSpy = mockFetch([
      jsonResponse('/api/loader/options', loaderOptions()),
      jsonResponse('/api/loader/drafts', loaderDraft({ draftId: 11, title: 'Draft task', taskName: 'Draft task' }), 201),
      jsonResponse('/api/loader/drafts/11', loaderDraft({ draftId: 11, title: 'Draft task updated', taskName: 'Draft task updated' })),
    ])

    render(<LoaderPage />)
    await unlock()

    expect(screen.getByText('Not saved yet')).toBeTruthy()
    await userEvent.type(screen.getByLabelText('Task name'), 'Draft task')
    expect(screen.getByText('Unsaved changes')).toBeTruthy()

    await userEvent.click(screen.getByRole('button', { name: 'Save draft' }))
    expect(await screen.findByText('All changes saved')).toBeTruthy()

    await userEvent.clear(screen.getByLabelText('Task name'))
    await userEvent.type(screen.getByLabelText('Task name'), 'Draft task updated')
    expect(screen.getByText('Unsaved changes')).toBeTruthy()

    await userEvent.click(screen.getByRole('button', { name: 'Save draft' }))
    expect(await screen.findByText('All changes saved')).toBeTruthy()

    const draftCalls = fetchSpy.mock.calls
      .map(([input]) => requestUrl(input))
      .filter((url) => url.endsWith('/api/loader/drafts') || url.endsWith('/api/loader/drafts/11'))
    expect(draftCalls).toEqual(['/api/loader/drafts', '/api/loader/drafts/11'])
  })

  it('warns before leaving or switching away from a dirty draft', async () => {
    mockFetch([jsonResponse('/api/loader/options', loaderOptions())])
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(false)

    render(<LoaderPage />)
    await unlock()
    await userEvent.type(screen.getByLabelText('Task name'), 'Dirty draft')


    const beforeUnloadEvent = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(beforeUnloadEvent)
    expect(beforeUnloadEvent.defaultPrevented).toBe(true)

    await userEvent.click(screen.getByRole('button', { name: 'Lock' }))
    expect(confirmSpy).toHaveBeenCalledWith('You have unsaved changes. Leave without saving?')
    expect(screen.getByRole('heading', { name: 'Project' })).toBeTruthy()

    await userEvent.click(screen.getByRole('button', { name: 'Open drafts' }))
    expect(confirmSpy).toHaveBeenCalledTimes(2)
    expect(screen.queryByRole('heading', { name: 'Open draft' })).toBeNull()
  })

  it('allows preview without a thumbnail but blocks submit until a thumbnail is selected', async () => {
    mockFetch([
      jsonResponse('/api/loader/options', loaderOptions()),
      jsonResponse('/api/loader/drafts', loaderDraft({ draftId: 12, title: 'Loader Task', taskName: 'Loader Task' }), 201),
      jsonResponse('/api/loader/drafts/12/preview', { previewId: 'preview-1', name: 'Preview Task', content: [] }),
    ])

    render(<LoaderPage />)
    await unlock()
    await fillRequiredFields()
    await addTextBlock('Preview text')

    await userEvent.click(screen.getByRole('button', { name: 'Preview' }))
    await waitFor(() => expect(window.open).toHaveBeenCalledWith('', '_blank'))
    await waitFor(() => expect(previewWindow.location.assign).toHaveBeenCalledWith('/preview'))
    expect(previewWindow.sessionStorage.setItem).toHaveBeenCalledWith(
      LOADER_PREVIEW_STORAGE_KEY,
      JSON.stringify({ previewId: 'preview-1', name: 'Preview Task', content: [] }),
    )
    expect(sessionStorage.getItem(LOADER_PREVIEW_STORAGE_KEY)).toBeNull()
    expect(previewWindow.close).not.toHaveBeenCalled()
    expect(fetchCallsTo('/api/preview')).toEqual([])
    expect(draftPreviewCallSequence()).toEqual(['/api/loader/drafts', '/api/loader/drafts/12/preview'])

    await userEvent.click(screen.getByRole('button', { name: 'Publish task' }))

    expect(await screen.findByText('Thumbnail image is required before submitting.')).toBeTruthy()
  })

  it('closes the pre-opened preview tab when preview generation fails', async () => {
    mockFetch([
      jsonResponse('/api/loader/options', loaderOptions()),
      jsonResponse('/api/loader/drafts', loaderDraft({ draftId: 13, title: 'Loader Task', taskName: 'Loader Task' }), 201),
      jsonResponse('/api/loader/drafts/13/preview', { message: 'Could not process preview image.' }, 500),
    ])

    render(<LoaderPage />)
    await unlock()
    await fillRequiredFields()
    await addTextBlock('Preview text')

    await userEvent.click(screen.getByRole('button', { name: 'Preview' }))

    await waitFor(() => expect(window.open).toHaveBeenCalledWith('', '_blank'))
    expect(await screen.findByText('Could not process preview image.')).toBeTruthy()
    expect(previewWindow.close).toHaveBeenCalledOnce()
    expect(previewWindow.location.assign).not.toHaveBeenCalled()
  })

  it('publishes a saved draft with thumbnail and navigates to the created task', async () => {
    mockFetch([
      jsonResponse('/api/loader/options', loaderOptions()),
      jsonResponse('/api/loader/drafts', loaderDraft({ draftId: 14, title: 'Loader Task', taskName: 'Loader Task', thumbnail: true }), 201),
      jsonResponse('/api/loader/drafts/14/publish', { projectId: '0888', taskNo: 7, taskUrl: '/projects/0888/7', hasLocalContent: true }, 201),
    ])

    render(<LoaderPage />)
    await unlock()
    await fillRequiredFields()
    await addTextBlock('Submit text')
    await userEvent.upload(screen.getByLabelText('Thumbnail'), new File(['thumb'], 'thumb.png', { type: 'image/png' }))
    await userEvent.click(screen.getByRole('button', { name: 'Publish task' }))

    await waitFor(() => expect(navigateTo).toHaveBeenCalledWith('/tasks/0888/7'))
    expect(draftPublishCallSequence()).toEqual(['/api/loader/drafts', '/api/loader/drafts/14/publish'])
  })

  it('keeps the draft open when publication fails', async () => {
    mockFetch([
      jsonResponse('/api/loader/options', loaderOptions()),
      jsonResponse('/api/loader/drafts', loaderDraft({ draftId: 15, title: 'Loader Task', taskName: 'Loader Task', thumbnail: true }), 201),
      jsonResponse('/api/loader/drafts/15/publish', { message: 'Loader request validation failed.' }, 400),
    ])

    render(<LoaderPage />)
    await unlock()
    await fillRequiredFields()
    await addTextBlock('Submit text')
    await userEvent.upload(screen.getByLabelText('Thumbnail'), new File(['thumb'], 'thumb.png', { type: 'image/png' }))
    await userEvent.click(screen.getByRole('button', { name: 'Publish task' }))

    expect(await screen.findByText('Loader request validation failed.')).toBeTruthy()
    expect(navigateTo).not.toHaveBeenCalled()
    expect(screen.getByRole('heading', { name: 'Project' })).toBeTruthy()
  })

  it('discards an open saved draft and returns to the entry screen', async () => {
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true)
    mockFetch([
      jsonResponse('/api/loader/options', loaderOptions()),
      jsonResponse('/api/loader/drafts', {
        drafts: [loaderDraft({ draftId: 16, title: 'Draft to discard', taskName: 'Draft to discard' })],
      }),
      jsonResponse('/api/loader/drafts/16/discard', {
        ...loaderDraft({ draftId: 16, title: 'Draft to discard', taskName: 'Draft to discard' }),
        status: 'discarded',
      }),
    ])

    render(<LoaderPage />)
    await unlockToEntry()
    await userEvent.click(screen.getByRole('button', { name: /Open draft/ }))
    await userEvent.click(await screen.findByRole('button', { name: /Draft to discard/ }))
    await userEvent.click(await screen.findByRole('button', { name: 'Discard draft' }))

    expect(confirmSpy).toHaveBeenCalledWith('Discard this draft? This cannot be undone.')
    expect(await screen.findByText('Draft discarded.')).toBeTruthy()
    expect(screen.getByRole('button', { name: /Create new/ })).toBeTruthy()
    expect(fetchCallsTo('/api/loader/drafts/16/discard')).toEqual(['/api/loader/drafts/16/discard'])
    expect(screen.queryByRole('button', { name: 'Discard draft' })).toBeNull()
  })

  it('does not discard when the editor cancels confirmation', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    mockFetch([
      jsonResponse('/api/loader/options', loaderOptions()),
      jsonResponse('/api/loader/drafts', {
        drafts: [loaderDraft({ draftId: 17, title: 'Keep draft', taskName: 'Keep draft' })],
      }),
    ])

    render(<LoaderPage />)
    await unlockToEntry()
    await userEvent.click(screen.getByRole('button', { name: /Open draft/ }))
    await userEvent.click(await screen.findByRole('button', { name: /Keep draft/ }))
    await userEvent.click(await screen.findByRole('button', { name: 'Discard draft' }))

    expect(fetchCallsTo('/api/loader/drafts/17/discard')).toEqual([])
    expect(screen.getByRole('heading', { name: 'Project' })).toBeTruthy()
  })

  it('keeps the draft open when discard fails', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    mockFetch([
      jsonResponse('/api/loader/options', loaderOptions()),
      jsonResponse('/api/loader/drafts', {
        drafts: [loaderDraft({ draftId: 18, title: 'Rejected discard', taskName: 'Rejected discard' })],
      }),
      jsonResponse('/api/loader/drafts/18/discard', { message: 'Only active drafts can be discarded.' }, 400),
    ])

    render(<LoaderPage />)
    await unlockToEntry()
    await userEvent.click(screen.getByRole('button', { name: /Open draft/ }))
    await userEvent.click(await screen.findByRole('button', { name: /Rejected discard/ }))
    await userEvent.click(await screen.findByRole('button', { name: 'Discard draft' }))

    expect(await screen.findByText('Only active drafts can be discarded.')).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Project' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Discard draft' })).toBeTruthy()
  })


  it('locks save preview and publish while discard is pending', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = requestUrl(input)

      if (url.endsWith('/api/loader/options')) {
        return Promise.resolve(jsonFetchResponse(loaderOptions()))
      }

      if (url.endsWith('/api/loader/drafts')) {
        return Promise.resolve(jsonFetchResponse({
          drafts: [loaderDraft({ draftId: 19, title: 'Pending discard', taskName: 'Pending discard' })],
        }))
      }

      if (url.endsWith('/api/loader/drafts/19/discard')) {
        return new Promise<Response>(() => undefined)
      }

      return Promise.reject(new Error(`Unexpected fetch: ${url}`))
    })

    render(<LoaderPage />)
    await unlockToEntry()
    await userEvent.click(screen.getByRole('button', { name: /Open draft/ }))
    await userEvent.click(await screen.findByRole('button', { name: /Pending discard/ }))
    await userEvent.click(await screen.findByRole('button', { name: 'Discard draft' }))

    await waitFor(() => expect((screen.getByRole('button', { name: 'Save draft' }) as HTMLButtonElement).disabled).toBe(true))
    expect((screen.getByRole('button', { name: 'Preview' }) as HTMLButtonElement).disabled).toBe(true)
    expect((screen.getByRole('button', { name: 'Publish task' }) as HTMLButtonElement).disabled).toBe(true)
    expect((screen.getByRole('button', { name: 'Discarding...' }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('validates linked content independently from local blocks', async () => {
    mockFetch([jsonResponse('/api/loader/options', loaderOptions())])

    render(<LoaderPage />)
    await unlock()
    await fillRequiredFields()
    await userEvent.selectOptions(screen.getByLabelText('Content type'), 'link_page')
    await userEvent.click(screen.getByRole('button', { name: 'Preview' }))

    expect(await screen.findByText('External link is required for linked content.')).toBeTruthy()
  })
})

async function unlockToEntry() {
  await userEvent.type(screen.getByLabelText('Password'), 'atlas-demo')
  await userEvent.click(screen.getByRole('button', { name: 'Unlock loader' }))
  await screen.findByRole('button', { name: /Create new/ })
}

async function unlock() {
  await unlockToEntry()
  await userEvent.click(screen.getByRole('button', { name: /Create new/ }))
}

async function fillRequiredFields() {
  await userEvent.type(screen.getByLabelText('Task name'), 'Loader Task')
  await userEvent.type(screen.getByLabelText('Task year'), '2026')
  await userEvent.type(screen.getByLabelText('Team members'), 'sam')
  await userEvent.click(screen.getByRole('button', { name: 'Sam Navarro' }))
}

async function addTextBlock(text: string) {
  await userEvent.selectOptions(screen.getByLabelText('Content blocks'), 'single-text')
  await userEvent.click(screen.getByRole('button', { name: 'Add block' }))
  await userEvent.type(screen.getByLabelText('Text 1'), text)
}

function loaderDraft({ draftId, title, taskName, thumbnail = false, intent = 'create_task', sourceProjectId = null, sourceTaskNo = null, projectContext, productionMedia = false }: { draftId: number; title: string; taskName: string; thumbnail?: boolean; intent?: string; sourceProjectId?: string | null; sourceTaskNo?: number | null; projectContext?: LoaderOptions['projects'][number]; productionMedia?: boolean }) {
  return {
    draftId,
    status: 'active',
    intent,
    title,
    payload: {
      projectMode: 'existing',
      projectSelect: '0888',
      projectCode: '',
      projectName: '',
      projectYear: '',
      projectClient: '',
      projectCollaborators: '',
      projectConfidential: true,
      taskName,
      taskYear: '2026',
      visibilityId: '1',
      categoryId: '1',
      selectedPeople: [1],
      thumbnail: thumbnail ? { draftMedia: { draftMediaId: 70, filename: 'thumb.webp', originalFilename: 'thumb.png', contentType: 'image/png', byteSize: 5, url: '/api/loader/draft-media/70' } } : productionMedia ? { productionMedia: { filename: 'thumbnail.webp', url: '/assets/0888_Design_Atlas/002_Facade_Review/thumbnail.webp' } } : null,
      contentType: 'upload_new',
      externalLink: '',
      blocks: productionMedia ? [{ id: 'source-block-0', type: 'single-image', texts: [], images: [{ id: 'source-image-0-0', file: null, caption: 'Existing image caption', productionMedia: { filename: '00a.webp', url: '/assets/0888_Design_Atlas/002_Facade_Review/00a.webp' } }], videos: [] }] : [],
      projectContext,
    },
    sourceProjectId,
    sourceTaskNo,
    publishedProjectId: null,
    publishedTaskNo: null,
    createdAt: '2026-09-16T10:00:00Z',
    updatedAt: '2026-09-16T12:30:00Z',
  }
}


function loaderTask({ projectId, projectName, taskNo, taskName, taskYear, thumbnailUrl = null }: { projectId: string; projectName: string; taskNo: number; taskName: string; taskYear: number; thumbnailUrl?: string | null }) {
  return { projectId, projectName, taskNo, taskName, taskYear, thumbnailUrl }
}

function loaderOptions(): LoaderOptions {
  return {
    projects: [{ projectId: '0888', name: 'Design Atlas', year: 2026, confidential: true }],
    categories: [{ categoryId: 1, name: 'Knowledge' }],
    visibility: [{ visibilityId: 1, name: 'Internal' }],
    users: [{ userId: 1, name: 'Sam', surname: 'Navarro', portrait: 'sam.webp' }],
  }
}

function inputValue(label: string) {
  return (screen.getByLabelText(label) as HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement).value
}

function jsonResponse(url: string, body: unknown, status = 200) {
  return { url, body, status }
}



function draftPublishCallSequence() {
  const fetchMock = vi.mocked(globalThis.fetch)
  return fetchMock.mock.calls
    .map(([input]) => requestUrl(input))
    .filter((url) => url.endsWith('/api/loader/drafts') || /\/api\/loader\/drafts\/\d+\/publish$/.test(url))
}

function draftPreviewCallSequence() {
  const fetchMock = vi.mocked(globalThis.fetch)
  return fetchMock.mock.calls
    .map(([input]) => requestUrl(input))
    .filter((url) => url.endsWith('/api/loader/drafts') || /\/api\/loader\/drafts\/\d+\/preview$/.test(url))
}

function fetchCallsTo(path: string) {
  const fetchMock = vi.mocked(globalThis.fetch)
  return fetchMock.mock.calls.map(([input]) => requestUrl(input)).filter((url) => url.endsWith(path))
}

function requestUrl(input: Parameters<typeof fetch>[0]) {
  return typeof input === 'string' ? input : 'url' in input ? input.url : input.toString()
}


function jsonFetchResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function mockFetch(responses: Array<{ url: string; body: unknown; status: number }>) {
  const queue = [...responses]
  const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const url = requestUrl(input)
    const responseIndex = queue.findIndex((item) => url.endsWith(item.url))
    const response = responseIndex >= 0 ? queue[responseIndex] : null

    if (!response || !url.endsWith(response.url)) {
      throw new Error(`Unexpected fetch: ${url}`)
    }

    if (response.url !== '/api/loader/options') {
      queue.splice(responseIndex, 1)
    }

    return jsonFetchResponse(response.body, response.status)
  })
  return fetchSpy
}

function withoutRandomUUID() {
  const originalCrypto = globalThis.crypto
  const cryptoWithoutRandomUUID = Object.create(originalCrypto) as Crypto

  Object.defineProperty(cryptoWithoutRandomUUID, 'randomUUID', {
    configurable: true,
    value: undefined,
  })
  Object.defineProperty(cryptoWithoutRandomUUID, 'getRandomValues', {
    configurable: true,
    value: originalCrypto.getRandomValues.bind(originalCrypto),
  })

  vi.stubGlobal('crypto', cryptoWithoutRandomUUID)
}
