import { describe, expect, it, vi } from 'vitest'
import { askRag } from './rag'

const ragResponse = {
  answer: 'Design Atlas / Sample RAG Project: Lunar habitat studies use regolith shielding.',
  citations: [
    {
      project_id: '0888',
      task_no: 1,
      project_name: 'Design Atlas',
      task_name: 'Sample RAG Project',
      chunk_id: '0888_1_0_text_0_0000',
      content_type: 'text',
      snippet: 'Lunar habitat studies use regolith shielding.',
      source_uri: '/tasks/0888/1',
      score: 1,
    },
  ],
  project_ids: ['0888'],
}

describe('askRag', () => {
  it('uses the API RAG endpoint so Vite local dev proxies the request to Flask', async () => {
    const controller = new AbortController()
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(ragResponse))
    vi.stubGlobal('fetch', fetchMock)

    await expect(askRag('lunar habitat', controller.signal)).resolves.toEqual(ragResponse)

    expect(fetchMock).toHaveBeenCalledWith('/api/rag', {
      method: 'POST',
      headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: 'lunar habitat' }),
      signal: controller.signal,
    })
  })
})

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}
