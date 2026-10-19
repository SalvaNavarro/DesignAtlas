import type { TaskCard } from '../types/task'

export type RagSource = 'azure_search' | 'keyword'

export interface RagRetrieval {
  backend: string
  fallback: boolean
  reason: string | null
  status: 'complete' | 'partial'
  azure: 'success' | 'disabled' | 'not_selected' | 'unavailable'
  keyword: 'success' | 'unavailable'
}

export interface RagCitation {
  project_id: string
  task_no: number
  project_name: string
  task_name: string
  chunk_id: string
  content_type: string
  snippet: string
  source_uri: string
  score: number
  source?: RagSource
}

export interface RagGeneration {
  status: 'generated' | 'excerpts'
  reason: string | null
  citation_numbers: number[]
}

export interface RagResponse {
  answer: string
  citations: RagCitation[]
  project_ids: string[]
  retrieval?: RagRetrieval
  generation?: RagGeneration
}

function isCitation(value: unknown): value is RagCitation {
  if (typeof value !== 'object' || value === null) return false
  const citation = value as Partial<RagCitation>
  return typeof citation.project_id === 'string' && typeof citation.task_no === 'number' &&
    typeof citation.project_name === 'string' && typeof citation.task_name === 'string' &&
    typeof citation.chunk_id === 'string' && typeof citation.content_type === 'string' &&
    typeof citation.snippet === 'string' && typeof citation.source_uri === 'string' &&
    typeof citation.score === 'number' && (citation.source === undefined || citation.source === 'azure_search' || citation.source === 'keyword')
}

function isRagResponse(value: unknown): value is RagResponse {
  if (typeof value !== 'object' || value === null) return false
  const response = value as Partial<RagResponse>
  return typeof response.answer === 'string' && Array.isArray(response.citations) &&
    response.citations.every(isCitation) && Array.isArray(response.project_ids) &&
    response.project_ids.every((projectId) => typeof projectId === 'string') &&
    (response.retrieval === undefined || isRetrieval(response.retrieval)) &&
    (response.generation === undefined || isGeneration(response.generation, response.citations.length))
}

export async function askRag(message: string, signal?: AbortSignal): Promise<RagResponse> {
  const response = await fetch('/api/rag', {
    method: 'POST',
    headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: JSON.stringify({ message }),
    signal,
  })
  const data: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    if (typeof data === 'object' && data !== null && 'message' in data) {
      const errorMessage = (data as { message?: unknown }).message
      if (typeof errorMessage === 'string') throw new Error(errorMessage)
    }
    throw new Error(`Could not search the knowledge base (${response.status})`)
  }
  if (!isRagResponse(data)) throw new Error('The knowledge base response was not in the expected format.')
  return data
}

export function selectCitedTasks(tasks: TaskCard[], citations: RagCitation[]): TaskCard[] {
  const tasksById = new Map(tasks.map((task) => [`${task.projectId}:${task.taskNo}`, task]))
  const seen = new Set<string>()
  return citations.flatMap((citation) => {
    const key = `${citation.project_id}:${citation.task_no}`
    const task = tasksById.get(key)
    if (!task || seen.has(key)) return []
    seen.add(key)
    return [task]
  })
}


function isRetrieval(value: unknown): value is RagRetrieval {
  if (typeof value !== 'object' || value === null) return false
  const metadata = value as Partial<RagRetrieval>
  return typeof metadata.backend === 'string' && typeof metadata.fallback === 'boolean' &&
    (metadata.reason === null || typeof metadata.reason === 'string') &&
    (metadata.status === 'complete' || metadata.status === 'partial') &&
    ['success', 'disabled', 'not_selected', 'unavailable'].includes(metadata.azure ?? '') &&
    ['success', 'unavailable'].includes(metadata.keyword ?? '')
}

export function ragSourceLabel(source?: RagSource): string | undefined {
  if (source === 'azure_search') return 'Azure AI'
  if (source === 'keyword') return 'Keyword Search'
  return undefined
}

export function citedTaskLabels(citations: RagCitation[]): Map<string, string> {
  const labels = new Map<string, string>()
  for (const citation of citations) {
    const key = `${citation.project_id}:${citation.task_no}`
    const label = ragSourceLabel(citation.source)
    if (label && (!labels.has(key) || citation.source === 'azure_search')) labels.set(key, label)
  }
  return labels
}


function isGeneration(value: unknown, count: number): value is RagGeneration {
  if (typeof value !== 'object' || value === null) return false
  const generation = value as Partial<RagGeneration>
  return (generation.status === 'generated' || generation.status === 'excerpts') &&
    (generation.reason === null || typeof generation.reason === 'string') &&
    Array.isArray(generation.citation_numbers) && generation.citation_numbers.every(
      (number) => Number.isInteger(number) && number > 0 && number <= count,
    )
}
