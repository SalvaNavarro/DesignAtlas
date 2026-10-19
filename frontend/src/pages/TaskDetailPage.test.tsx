import { act, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import { fetchTaskDetail } from '../api/tasks'
import { citationDestination } from '../utils/citationNavigation'
import type { RagCitation } from '../api/rag'
import type { TaskDetail } from '../types/task'
import { TaskDetailPage } from './TaskDetailPage'

vi.mock('../api/tasks', () => ({ fetchTaskDetail: vi.fn() }))
const citation: RagCitation = {
  project_id: 'P_1', task_no: 2, project_name: 'Project', task_name: 'Task',
  chunk_id: 'P_1_2_7_text_4_0001', content_type: 'text', snippet: 'Cited passage', source_uri: '', score: 1,
}
const task: TaskDetail = {
  projectId: 'P_1', taskNo: 2, taskYear: 2026, name: 'Task', hasLocalContent: true,
  project: { projectId: 'P_1', name: 'Project', year: 2026, confidential: false },
  content: [
    { blockNo: 7, type: 'single-text', texts: ['Another paragraph', 'Cited   passage in a longer paragraph'], textAnchors: ['rag-block-7-text-1', 'rag-block-7-text-4'] },
    { blockNo: 8, type: 'single-image', imagesWithCaptions: [{ src: '/image.webp', caption: 'Image evidence', sourceAnchor: 'rag-block-8-image_caption-b' }] },
    { blockNo: 9, type: 'single-video', videosWithCaptions: [{ src: '/video.mp4', caption: 'Video evidence', sourceAnchor: 'rag-block-9-video_caption-2' }] },
  ],
}
const scroll = vi.fn()
beforeEach(() => {
  vi.mocked(fetchTaskDetail).mockReset().mockResolvedValue(task)
  vi.stubGlobal('IntersectionObserver', class { observe() {} disconnect() {} })
  HTMLElement.prototype.scrollIntoView = scroll
  scroll.mockClear()
  window.history.replaceState(null, '', citationDestination(citation).href)
})

it('waits for task content and scrolls to the identified paragraph, not another paragraph', async () => {
  let resolve!: (task: TaskDetail) => void
  vi.mocked(fetchTaskDetail).mockReturnValue(new Promise(done => { resolve = done }))
  render(<TaskDetailPage projectId="P_1" taskNo={2} />)
  expect(scroll).not.toHaveBeenCalled()
  await act(async () => resolve(task))
  const paragraph = screen.getByText('Cited passage in a longer paragraph')
  expect(scroll.mock.instances[0]).toBe(paragraph)
  expect(paragraph.classList.contains('citation-highlight')).toBe(true)
  expect(screen.queryByText('The cited passage could not be located.')).toBeNull()
})

it.each([
  ['image_caption', 'P_1_2_8_image_caption_b_0000', 'Image evidence', 'rag-block-8-image_caption-b'],
  ['video_caption', 'P_1_2_9_video_caption_2_0000', 'Video evidence', 'rag-block-9-video_caption-2'],
  ['metadata', 'P_1_2_0_metadata_0_0000', 'Task metadata not rendered verbatim', 'rag-task-details'],
])('targets %s content', async (content_type, chunk_id, snippet, anchor) => {
  window.history.replaceState(null, '', citationDestination({ ...citation, content_type, chunk_id, snippet }).href)
  render(<TaskDetailPage projectId="P_1" taskNo={2} />)
  await waitFor(() => expect(scroll).toHaveBeenCalled())
  expect(scroll.mock.instances[0]).toBe(document.getElementById(anchor))
})

it.each([
  { ...citation, chunk_id: 'P_1_2_7_text_99_0000' },
  { ...citation, snippet: 'Removed from an otherwise surviving paragraph' },
  { ...citation, chunk_id: 'unknown-old-id' },
])('reports missing or changed evidence instead of jumping to the wrong paragraph', async source => {
  window.history.replaceState(null, '', citationDestination(source).href)
  render(<TaskDetailPage projectId="P_1" taskNo={2} />)
  expect(await screen.findByText('The cited passage could not be located.')).toBeTruthy()
  expect(scroll).not.toHaveBeenCalled()
})

it('does not report a missing citation on ordinary task visits', async () => {
  window.history.replaceState(null, '', '/tasks/P_1/2')
  render(<TaskDetailPage projectId="P_1" taskNo={2} />)
  await screen.findByText('Cited passage in a longer paragraph')
  expect(scroll).not.toHaveBeenCalled()
  expect(screen.queryByText('The cited passage could not be located.')).toBeNull()
})
