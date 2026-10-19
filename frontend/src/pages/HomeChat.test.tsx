import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fetchTaskCategories, fetchTaskPage, fetchTasks } from '../api/tasks'
import { askRag, type RagResponse, type RagCitation } from '../api/rag'
import { HomePage } from './HomePage'
import App from '../App'
import type { TaskCard, TaskPageResponse } from '../types/task'

vi.mock('../api/tasks', () => ({ fetchTaskCategories: vi.fn(), fetchTaskPage: vi.fn(), fetchTasks: vi.fn() }))
vi.mock('../api/rag', async () => ({ ...await vi.importActual('../api/rag'), askRag: vi.fn() }))
const task = (name: string, taskNo = 1): TaskCard => ({ projectId: 'P1', taskNo, name, projectName: 'Project one', hasLocalContent: true })
const page = (tasks: TaskCard[], overrides: Partial<TaskPageResponse> = {}): TaskPageResponse => ({ tasks, total: tasks.length, offset: 0, limit: 24, hasMore: false, ...overrides })

beforeEach(() => {
  window.history.replaceState(null, '', '/')
  vi.mocked(fetchTaskCategories).mockReset().mockResolvedValue([{ categoryId: 2, name: 'Research' }])
  vi.mocked(fetchTaskPage).mockReset().mockResolvedValue(page([task('Browsing Task')]))
  vi.mocked(fetchTasks).mockReset().mockResolvedValue([])
  vi.mocked(askRag).mockReset()
  vi.stubGlobal('IntersectionObserver', undefined)
  vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
})

describe('Home Chat through the homepage', () => {
  it('opens all-category work and restores the preceding category and loaded cards on Back', async () => {
    vi.mocked(fetchTaskPage)
      .mockResolvedValueOnce(page([task('Initial Task')]))
      .mockResolvedValueOnce(page([task('Research Task', 2)]))
      .mockResolvedValueOnce(page([task('All-category Task', 3)]))
    render(<HomePage />)
    await screen.findByRole('heading', { name: 'Initial Task' })
    await userEvent.selectOptions(screen.getByLabelText('Category'), '2')
    await screen.findByRole('heading', { name: 'Research Task' })
    await userEvent.click(screen.getByRole('button', { name: 'Chat with the data BETA' }))
    expect(await screen.findByRole('heading', { name: 'All-category Task' })).toBeTruthy()
    expect(screen.queryByLabelText('Category')).toBeNull()
    expect(screen.getByText('Searching all categories')).toBeTruthy()
    expect(screen.getByRole('link', { name: /All-category Task.*opens in a new tab/ }).getAttribute('target')).toBe('_blank')
    await userEvent.click(screen.getByRole('button', { name: 'Back' }))
    expect(screen.getByRole('heading', { name: 'Research Task' })).toBeTruthy()
    expect((screen.getByLabelText('Category') as HTMLSelectElement).value).toBe('2')
    expect(fetchTaskPage).toHaveBeenCalledTimes(3)
  })
})

it('discards a late browsing page after opening chat and restores a resumable snapshot', async () => {
  let resolvePage!: (result: TaskPageResponse) => void
  vi.mocked(fetchTaskPage)
    .mockResolvedValueOnce(page([task('Saved Task')], { hasMore: true, total: 2 }))
    .mockReturnValueOnce(new Promise(resolve => { resolvePage = resolve }))
    .mockResolvedValueOnce(page([task('Chat Task', 3)]))
    .mockResolvedValueOnce(page([task('Next Task', 2)], { offset: 1 }))
  render(<HomePage />)
  await screen.findByRole('heading', { name: 'Saved Task' })
  await userEvent.click(screen.getByRole('button', { name: 'Load more' }))
  const cancelledSignal = vi.mocked(fetchTaskPage).mock.calls[1][1]
  await userEvent.click(screen.getByRole('button', { name: 'Chat with the data BETA' }))
  await screen.findByRole('heading', { name: 'Chat Task' })
  expect(cancelledSignal?.aborted).toBe(true)
  await act(async () => resolvePage(page([task('Stale Task', 9)], { offset: 1 })))
  await userEvent.click(screen.getByRole('button', { name: 'Back' }))
  expect(screen.queryByRole('heading', { name: 'Stale Task' })).toBeNull()
  expect(screen.getByRole('heading', { name: 'Saved Task' })).toBeTruthy()
  await userEvent.click(screen.getByRole('button', { name: 'Load more' }))
  expect(await screen.findByRole('heading', { name: 'Next Task' })).toBeTruthy()
})

function citation(name: string, taskNo: number, source: 'azure_search' | 'keyword' = 'azure_search'): RagCitation {
  return { project_id: 'P1', task_no: taskNo, project_name: 'Project one', task_name: name, chunk_id: name + taskNo, content_type: 'text', snippet: 'Evidence', source_uri: '', score: 1, source }
}
const answer = (citations: RagCitation[]): RagResponse => ({ answer: 'Evidence [1]', citations, project_ids: ['P1'], generation: { status: 'generated', reason: null, citation_numbers: [1] } })
async function openChat() {
  render(<HomePage />)
  await screen.findByRole('heading', { name: 'Browsing Task' })
  await userEvent.click(screen.getByRole('button', { name: 'Chat with the data BETA' }))
  await screen.findByText('Searching all categories')
}
it('asks independently and renders finite off-page Task matches with source labels and new-tab citations', async () => {
  vi.mocked(fetchTasks).mockResolvedValue([task('Keyword Task', 4), task('Off-page Task', 8), task('Same Project Task', 9)])
  vi.mocked(askRag).mockResolvedValue(answer([citation('Keyword Task', 4, 'keyword'), citation('Off-page Task', 8), citation('Off-page Task', 8), citation('Same Project Task', 9)]))
  await openChat()
  await userEvent.type(screen.getByLabelText('Question'), 'habitats')
  expect(askRag).not.toHaveBeenCalled()
  await userEvent.keyboard('{Shift>}{Enter}{/Shift}assembly')
  expect(askRag).not.toHaveBeenCalled()
  await userEvent.keyboard('{Enter}')
  await screen.findByText('Retrieved Excerpts')
  expect(screen.getAllByRole('link', { name: /^Citation/ })).toHaveLength(4)
  expect(screen.getAllByText('Evidence', { exact: true })).toHaveLength(4)
  expect(document.querySelector('.rag-message__summary')?.childNodes.length).toBe(0)
  expect(screen.queryByText('Evidence [1]')).toBeNull()
  expect(askRag).toHaveBeenCalledWith('habitats\nassembly', expect.any(AbortSignal))
  const grid = within(screen.getByRole('region', { name: 'Work results' }))
  expect(grid.getAllByRole('heading', { level: 2 }).map(e => e.textContent)).toEqual(['Off-page Task', 'Same Project Task', 'Keyword Task'])
  expect(grid.getAllByText('Azure AI')).toHaveLength(2)
  expect(grid.getByText('Keyword Search')).toBeTruthy()
  expect(grid.getByText(/End of results . 3 Tasks/)).toBeTruthy()
  expect(screen.getByRole('link', { name: /Citation 1:.*opens in a new tab/ }).getAttribute('target')).toBe('_blank')
})

it('keeps prior results on failure and replaces them with an honest empty result on success', async () => {
  let reject!: (error: Error) => void
  vi.mocked(fetchTasks).mockResolvedValue([task('Matched Task', 8)])
  vi.mocked(askRag).mockResolvedValueOnce(answer([citation('Matched Task', 8)]))
    .mockReturnValueOnce(new Promise((_resolve, rejectRequest) => { reject = rejectRequest }))
    .mockResolvedValueOnce(answer([]))
  await openChat()
  await userEvent.type(screen.getByLabelText('Question'), 'first{Enter}')
  await screen.findByRole('heading', { name: 'Matched Task' })
  await userEvent.type(screen.getByLabelText('Question'), 'second{Enter}')
  expect(screen.getByRole('heading', { name: 'Matched Task' })).toBeTruthy()
  await userEvent.type(screen.getByLabelText('Question'), 'draft{Enter}')
  expect(askRag).toHaveBeenCalledTimes(2)
  await act(async () => reject(new Error('Service unavailable')))
  expect(screen.getByRole('alert').textContent).toContain('Service unavailable')
  expect(screen.getByRole('heading', { name: 'Matched Task' })).toBeTruthy()
  await userEvent.clear(screen.getByLabelText('Question'))
  await userEvent.type(screen.getByLabelText('Question'), 'nothing{Enter}')
  expect(await screen.findByRole('heading', { name: 'No matching Tasks' })).toBeTruthy()
  expect(screen.queryByRole('heading', { name: 'Matched Task' })).toBeNull()
})

it('shows source excerpts, retrieval fallback and unresolved Task notices', async () => {
  vi.mocked(fetchTasks).mockResolvedValue([task('Available Task', 2)])
  vi.mocked(askRag).mockResolvedValue({
    ...answer([citation('Available Task', 2, 'keyword'), citation('Missing Task', 3, 'keyword')]),
    generation: { status: 'excerpts', reason: 'generation_unavailable', citation_numbers: [] },
    retrieval: { backend: 'keyword', fallback: true, reason: 'azure_unavailable', status: 'complete', azure: 'unavailable', keyword: 'success' },
  })
  await openChat()
  await userEvent.type(screen.getByLabelText('Question'), 'fallback{Enter}')
  expect(await screen.findByText('Retrieved Excerpts')).toBeTruthy()
  expect(screen.getByText('Azure AI is unavailable. Showing Keyword Search results.')).toBeTruthy()
  expect(screen.getByText('Some results could not be retrieved or displayed. The available Tasks are shown.')).toBeTruthy()
})

it.each(['Back', 'New chat', 'Show all work'])('ignores a late answer after %s and allows a new question', async action => {
  let resolve!: (result: RagResponse) => void
  vi.mocked(askRag).mockReturnValueOnce(new Promise(done => { resolve = done })).mockResolvedValueOnce({ ...answer([]), answer: 'Fresh answer' })
  await openChat()
  await userEvent.type(screen.getByLabelText('Question'), 'pending question{Enter}')
  const signal = vi.mocked(askRag).mock.calls[0][1]
  await userEvent.type(screen.getByLabelText('Question'), 'saved draft')
  await userEvent.click(screen.getByRole('button', { name: action }))
  if (action === 'Back') await userEvent.click(screen.getByRole('button', { name: 'Chat with the data BETA' }))
  expect(signal?.aborted).toBe(true)
  expect(askRag).toHaveBeenCalledTimes(1)
  const conversation = within(screen.getByRole('log', { name: 'Conversation' }))
  if (action === 'New chat') {
    expect(conversation.queryByText('pending question')).toBeNull()
    expect((screen.getByLabelText('Question') as HTMLTextAreaElement).value).toBe('')
  } else {
    expect(conversation.getByText(/Interrupted/)).toBeTruthy()
    expect((screen.getByLabelText('Question') as HTMLTextAreaElement).value).toBe('saved draft')
  }
  await userEvent.clear(screen.getByLabelText('Question'))
  await userEvent.type(screen.getByLabelText('Question'), 'fresh{Enter}')
  await screen.findByText('No excerpts found. Try a broader question.')
  await act(async () => resolve({ ...answer([]), answer: 'Stale answer' }))
  expect(screen.queryByText('Stale answer')).toBeNull()
  expect(screen.getByText('No excerpts found. Try a broader question.')).toBeTruthy()
})
it('keeps mobile answers in Chat, updates the Results count, and returns New chat to Chat', async () => {
  vi.stubGlobal('matchMedia', vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }))
  let resolve!: (response: RagResponse) => void
  vi.mocked(fetchTasks).mockResolvedValue([task('Mobile Match', 7)])
  vi.mocked(askRag).mockReturnValue(new Promise(done => { resolve = done }))
  await openChat()
  await userEvent.type(screen.getByLabelText('Question'), 'mobile{Enter}')
  await act(async () => resolve(answer([citation('Mobile Match', 7)])))
  expect(screen.getByRole('tab', { name: 'Chat' }).getAttribute('aria-selected')).toBe('true')
  await userEvent.click(screen.getByRole('tab', { name: 'Results (1)' }))
  expect(screen.getByRole('heading', { name: 'Mobile Match' })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Back' })).toBeTruthy()
  await userEvent.click(screen.getByRole('tab', { name: 'Chat' }))
  await userEvent.click(screen.getByRole('button', { name: 'New chat' }))
  expect(screen.getByRole('tab', { name: 'Chat' }).getAttribute('aria-selected')).toBe('true')
  expect(screen.queryByText('mobile')).toBeNull()
})
it('resumes completed answers, results and draft input; Show all work preserves them while New chat clears them', async () => {
  vi.mocked(fetchTasks).mockResolvedValue([task('Saved Match', 7)])
  vi.mocked(askRag).mockResolvedValue(answer([citation('Saved Match', 7)]))
  await openChat()
  await userEvent.type(screen.getByLabelText('Question'), 'completed question{Enter}')
  await screen.findByText('Retrieved Excerpts')
  await userEvent.type(screen.getByLabelText('Question'), 'unsent draft')
  await userEvent.click(screen.getByRole('button', { name: 'Back' }))
  await userEvent.click(screen.getByRole('button', { name: 'Chat with the data BETA' }))
  expect(screen.getByText('Retrieved Excerpts')).toBeTruthy()
  expect(screen.getByRole('heading', { name: 'Saved Match' })).toBeTruthy()
  expect((screen.getByLabelText('Question') as HTMLTextAreaElement).value).toBe('unsent draft')
  expect(askRag).toHaveBeenCalledTimes(1)
  await userEvent.click(screen.getByRole('button', { name: 'Show all work' }))
  await screen.findByRole('heading', { name: 'Browsing Task' })
  expect(screen.getByText('Retrieved Excerpts')).toBeTruthy()
  expect((screen.getByLabelText('Question') as HTMLTextAreaElement).value).toBe('unsent draft')
  await userEvent.click(screen.getByRole('button', { name: 'New chat' }))
  expect(screen.queryByText('Retrieved Excerpts')).toBeNull()
  expect((screen.getByLabelText('Question') as HTMLTextAreaElement).value).toBe('')
})

it.each(['search', 'Show all work', 'New chat'])('does not let an old chat Task Page overwrite %s', async action => {
  let resolvePage!: (value: TaskPageResponse) => void
  let resolveAnswer!: (value: RagResponse) => void
  vi.mocked(fetchTaskPage).mockResolvedValueOnce(page([task('Browsing Task')]))
    .mockResolvedValueOnce(page([task('First Chat Task')], { hasMore: true, total: 2 }))
    .mockReturnValueOnce(new Promise(resolve => { resolvePage = resolve }))
    .mockResolvedValue(page([task('Reset Task', 8)]))
  vi.mocked(askRag).mockReturnValue(new Promise(resolve => { resolveAnswer = resolve }))
  await openChat()
  await screen.findByRole('heading', { name: 'First Chat Task' })
  await userEvent.click(screen.getByRole('button', { name: 'Load more' }))
  const pagingSignal = vi.mocked(fetchTaskPage).mock.calls[2][1]
  await userEvent.type(screen.getByLabelText('Question'), 'cancel pages{Enter}')
  if (action === 'search') {
    await act(async () => resolveAnswer(answer([])))
    await screen.findByRole('heading', { name: 'No matching Tasks' })
  } else {
    await userEvent.click(screen.getByRole('button', { name: action }))
    await screen.findByRole('heading', { name: 'Reset Task' })
  }
  expect(pagingSignal?.aborted).toBe(true)
  await act(async () => resolvePage(page([task('Stale paged Task', 9)], { offset: 1 })))
  expect(screen.queryByRole('heading', { name: 'Stale paged Task' })).toBeNull()
  if (action === 'search') expect(screen.getByRole('heading', { name: 'No matching Tasks' })).toBeTruthy()
  else expect(screen.getByRole('heading', { name: 'Reset Task' })).toBeTruthy()
})


it('restores the full home grid on every Knowledge Base link click', async () => {
  render(<App />)
  await screen.findByRole('heading', { name: 'Browsing Task' })
  for (let visit = 0; visit < 2; visit++) {
    await userEvent.selectOptions(screen.getByLabelText('Category'), '2')
    await userEvent.click(screen.getByRole('button', { name: 'Chat with the data BETA' }))
    expect(screen.getByLabelText('Question')).toBeTruthy()
    await userEvent.click(screen.getByRole('link', { name: 'Navigate to Design Atlas homepage' }))
    expect(await screen.findByRole('heading', { name: 'Latest Work' })).toBeTruthy()
    expect((screen.getByLabelText('Category') as HTMLSelectElement).value).toBe('')
    expect(screen.queryByLabelText('Question')).toBeNull()
    expect(await screen.findByRole('heading', { name: 'Browsing Task' })).toBeTruthy()
  }
})

it('removes the standalone AI Knowledge Base navigation and page', async () => {
  window.history.replaceState(null, '', '/rag')
  render(<App />)
  expect(screen.getByRole('heading', { name: 'Page not found' })).toBeTruthy()
  await userEvent.click(screen.getByRole('button', { name: 'Open menu' }))
  expect(screen.queryByRole('link', { name: 'AI Knowledge Base' })).toBeNull()
  await userEvent.click(screen.getByRole('link', { name: 'Navigate to Design Atlas homepage' }))
  expect(await screen.findByRole('heading', { name: 'Latest Work' })).toBeTruthy()
})

it('labels external citations and opens the available external source', async () => {
  vi.mocked(fetchTasks).mockResolvedValue([{ ...task('External Task'), hasLocalContent: false, link: 'https://example.com/source' }])
  vi.mocked(askRag).mockResolvedValue(answer([{ ...citation('External Task', 1), content_type: 'metadata' }]))
  await openChat()
  await userEvent.type(screen.getByLabelText('Question'), 'external{Enter}')
  const card = await screen.findByRole('link', { name: /^Citation 1:/ })
  expect(card.getAttribute('href')).toBe('https://example.com/source')
  expect(within(card).getByText('External source')).toBeTruthy()
  expect(within(card).getByText('Task details')).toBeTruthy()
})
