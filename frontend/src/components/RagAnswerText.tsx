import type { RagCitation, RagGeneration } from '../api/rag'

export function RagAnswerText({ text, citations = [], generation, newTab = false }: {
  text: string; citations?: RagCitation[]; generation?: RagGeneration; newTab?: boolean
}) {
  const generated = generation?.status === 'generated'
  const reasons: Record<string, string> = {
    no_approved_evidence: 'No current approved evidence was available for AI generation.',
    budget_unavailable: 'AI generation is paused because its shared allowance is exhausted or unavailable.',
    timeout: 'AI generation exceeded its time limit. Retrieved excerpts are shown instead.',
    generation_unavailable: 'AI generation is unavailable. Retrieved excerpts are shown instead.',
    context_limit: 'The question and evidence exceed the generation limit. Retrieved excerpts are shown instead.',
    configuration_unavailable: 'AI generation is not configured. Retrieved excerpts are shown instead.',
  }
  return <>
    <p className="rag-message__generation">{generated ? 'AI-generated answer' : 'Retrieved excerpts'}</p>
    <p className="rag-message__text">{text.split(/(\[\d+\])/g).map((part, index) => {
      const number = /^\[(\d+)\]$/.exec(part)?.[1]
      const source = number && generated && generation.citation_numbers.includes(Number(number)) ? citations[Number(number) - 1] : undefined
      return source ? <a key={index} href={'/tasks/' + encodeURIComponent(source.project_id) + '/' + source.task_no}
        target={newTab ? '_blank' : undefined} rel={newTab ? 'noopener noreferrer' : undefined}
        aria-label={`Source ${number}: ${source.project_name} / ${source.task_name}${newTab ? ' (opens in a new tab)' : ''}`}>{part}</a> : part
    })}</p>
    {generation?.reason && reasons[generation.reason] ? <p role="status">{reasons[generation.reason]}</p> : null}
  </>
}
