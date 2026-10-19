import type { RagCitation } from '../api/rag'
import type { TaskCard } from '../types/task'

export function citationDestination(citation: RagCitation, task?: TaskCard): { href: string; external: boolean } {
  const externalUrl = task?.hasLocalContent === false ? task.link : citation.source_uri
  if (externalUrl && /^https?:\/\//i.test(externalUrl)) return { href: externalUrl, external: true }

  const path = `/tasks/${encodeURIComponent(citation.project_id)}/${citation.task_no}`
  // Decode the existing index identity; project IDs may themselves contain underscores.
  const prefix = `${citation.project_id}_${citation.task_no}_`
  const match = citation.chunk_id.startsWith(prefix)
    ? /^(\d+)_(text|image_caption|video_caption)_([^_]+)_\d+$/.exec(citation.chunk_id.slice(prefix.length))
    : null
  const anchor = citation.content_type === 'metadata' ? 'rag-task-details'
    : match ? `rag-block-${match[1]}-${match[2]}-${match[3]}` : 'rag-missing'
  const fragment = new URLSearchParams({ 'rag-target': anchor })
  if (citation.content_type !== 'metadata') fragment.set('rag-excerpt', citation.snippet)
  return { href: `${path}#${fragment}`, external: false }
}

export function findCitationTarget(hash: string): { requested: boolean; element: HTMLElement | null } {
  const fragment = new URLSearchParams(hash.replace(/^#/, ''))
  const anchor = fragment.get('rag-target')
  if (!anchor) return { requested: false, element: null }
  const element = document.getElementById(anchor)
  const excerpt = fragment.get('rag-excerpt')
  const normalize = (text: string) => text.replace(/\s+/g, ' ').trim()
  const matches = element && (!excerpt || normalize(element.textContent ?? '').includes(normalize(excerpt)))
  return { requested: true, element: matches ? element : null }
}
