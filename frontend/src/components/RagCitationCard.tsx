import { ragSourceLabel, type RagCitation } from '../api/rag'
import type { TaskCard } from '../types/task'
import { citationDestination } from '../utils/citationNavigation'
import './RagCitationCard.css'

export function RagCitationCard({ citation, number, task }: {
  citation: RagCitation; number: number; task?: TaskCard
}) {
  const destination = citationDestination(citation, task)
  const provenance = ragSourceLabel(citation.source)
  return <a className="rag-citation" href={destination.href} target="_blank" rel="noopener noreferrer"
    aria-label={`Citation ${number}: ${citation.project_id} / ${citation.task_name}${provenance ? `, ${provenance}` : ''}${destination.external ? ', External source' : ''} (opens in a new tab)`}>
    <span className="rag-citation__title">{citation.project_id} / {citation.task_name}</span>
    <span className="rag-citation__eyebrow">
      <span>[{number}]{provenance ? ` \u00b7 ${provenance}` : ''}</span>
      {citation.content_type === 'metadata' ? <span>Task details</span> : null}
      {destination.external ? <span>External source</span> : null}
      <span className="rag-citation__arrow" aria-hidden="true">&#8599;</span>
    </span>
    <span className="rag-citation__excerpt">{citation.snippet}</span>
  </a>
}
