import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { askRag, citedTaskLabels, selectCitedTasks, type RagResponse } from '../api/rag'
import { fetchTasks } from '../api/tasks'
import type { TaskCard } from '../types/task'
import { useTaskPages } from '../hooks/useTaskPages'
import { TaskPageCards } from '../components/TaskPageCards'
import { HomeWorkTaskCard } from '../components/HomeWorkGrid'
import { RagCitationCard } from '../components/RagCitationCard'

interface Exchange {
  id: number
  question: string
  status: 'pending' | 'complete' | 'error' | 'interrupted'
  response?: RagResponse
  tasks?: TaskCard[]
  error?: string
}
interface Matches {
  tasks: TaskCard[]
  labels: Map<string, string>
  question: string
  incomplete: boolean
}
export function HomeChat({ active, onBack }: { active: boolean; onBack: () => void }) {
  const [tab, setTab] = useState<'chat' | 'results'>('chat')
  const [narrow, setNarrow] = useState(() => window.matchMedia?.('(max-width: 760px)').matches ?? false)
  useEffect(() => {
    const media = window.matchMedia?.('(max-width: 760px)')
    if (!media) return
    const update = () => setNarrow(media.matches)
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [])
  const [input, setInput] = useState('')
  const [messages, setMessages] = useState<Exchange[]>([])
  const [matches, setMatches] = useState<Matches | null>(null)
  const [pending, setPending] = useState(false)
  const [browseRevision, setBrowseRevision] = useState(0)
  const browsing = useTaskPages(null, active && !matches && !pending, browseRevision)
  const results = useRef<HTMLElement>(null)
  const transcript = useRef<HTMLDivElement>(null)
  const composer = useRef<HTMLTextAreaElement>(null)
  const resultScroll = useRef(0)
  const sequence = useRef(0)
  const request = useRef<AbortController | null>(null)
  useEffect(() => () => { request.current?.abort(); request.current = null }, [])
  useLayoutEffect(() => {
    if (active) {
      if (results.current) results.current.scrollTop = resultScroll.current
      composer.current?.focus({ preventScroll: true })
    }
  }, [active])
  useEffect(() => {
    if (active && transcript.current) {
      const latest = transcript.current.querySelector<HTMLElement>('.home-chat__message:last-child')
      if (latest) transcript.current.scrollTop += latest.getBoundingClientRect().top - transcript.current.getBoundingClientRect().top
    }
  }, [messages, active])
  function interrupt() {
    request.current?.abort()
    request.current = null
    setPending(false)
    setMessages(current => current.map(message => message.status === 'pending' ? { ...message, status: 'interrupted' } : message))
  }
  function back() {
    resultScroll.current = results.current?.scrollTop ?? 0
    interrupt()
    onBack()
  }
  function showAll(clearConversation = false) {
    interrupt()
    setMatches(null)
    setBrowseRevision(value => value + 1)
    resultScroll.current = 0
    if (results.current) results.current.scrollTop = 0
    if (clearConversation) { setMessages([]); setInput(''); setTab('chat') }
    composer.current?.focus({ preventScroll: true })
  }
  async function submitQuestion() {
    const question = input.trim()
    if (!question || request.current) return
    const controller = new AbortController()
    request.current = controller
    const id = ++sequence.current
    setMessages(current => [...current, { id, question, status: 'pending' }])
    setInput('')
    setPending(true)
    setTab('chat')
    try {
      const response = await askRag(question, controller.signal)
      if (controller.signal.aborted || request.current !== controller) return
      const tasks = response.citations.length ? await fetchTasks(controller.signal) : []
      if (controller.signal.aborted || request.current !== controller) return
      const ordered = [...response.citations].sort((a, b) => Number(b.source === 'azure_search') - Number(a.source === 'azure_search'))
      const selected = selectCitedTasks(tasks, ordered)
      const citedCount = new Set(response.citations.map(citation => citation.project_id + ':' + citation.task_no)).size
      setMatches({ tasks: selected, labels: citedTaskLabels(response.citations), question, incomplete: response.retrieval?.status === 'partial' || selected.length < citedCount })
      setMessages(current => current.map(message => message.id === id ? { ...message, status: 'complete', response, tasks: selected } : message))
      if (results.current) results.current.scrollTop = 0
      resultScroll.current = 0
    } catch (error) {
      if (controller.signal.aborted || request.current !== controller) return
      setMessages(current => current.map(message => message.id === id ? { ...message, status: 'error', error: error instanceof Error ? error.message : 'Could not search the knowledge base.' } : message))
    } finally {
      if (request.current === controller) { request.current = null; setPending(false) }
    }
  }
  if (!active) return null
  return <>
    {narrow ? <div className="home-chat-mobile">
      <button type="button" onClick={back}>Back</button>
      <div role="tablist" aria-label="Home Chat view">
        {(['chat', 'results'] as const).map(view => <button key={view} type="button" role="tab" id={'home-tab-' + view}
          aria-controls={'home-panel-' + view} aria-selected={tab === view} tabIndex={tab === view ? 0 : -1}
          onClick={() => setTab(view)} onKeyDown={event => {
            if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) {
              event.preventDefault()
              const next = event.key === 'Home' ? 'chat' : event.key === 'End' ? 'results' : view === 'chat' ? 'results' : 'chat'
              setTab(next)
              document.getElementById('home-tab-' + next)?.focus()
            }
          }}>{view === 'chat' ? 'Chat' : 'Results (' + (matches ? matches.tasks.length : browsing.tasks.length + ' loaded') + ')'}</button>)}
      </div>
    </div> : null}
    <div className="home-chat-layout">
    <section className="home-chat" id="home-panel-chat" role={narrow ? 'tabpanel' : 'region'} aria-labelledby={narrow ? 'home-tab-chat' : undefined} aria-label={narrow ? undefined : 'Home Chat'} hidden={narrow && tab !== 'chat'}>
      <div className="home-chat__toolbar">{!narrow ? <button type="button" onClick={back}>Back</button> : null}<span>Searching all categories</span><button type="button" onClick={() => showAll(true)}>New chat</button></div>
      <div className="home-chat__messages" ref={transcript} tabIndex={0} role="log" aria-label="Conversation">
        {!messages.length ? <div className="home-chat__intro"><h1>What would you like to explore?</h1><p>Ask about the ideas, methods and discoveries behind our work.</p></div> : null}
        {messages.map(message => <article key={message.id} className="home-chat__message">
          <h2>{message.question}</h2>
          {message.status === 'pending' ? <p role="status">Searching the knowledge base…</p> : null}
          {message.status === 'interrupted' ? <p>Interrupted — submit a new question to continue.</p> : null}
          {message.status === 'error' ? <p role="alert">{message.error} Your previous results are still available.</p> : null}
          {message.response ? <>
            <p className="rag-message__generation">Retrieved Excerpts</p>
            <div className="rag-message__summary" />
            {!message.response.citations.length ? <p role="status">No excerpts found. Try a broader question.</p> : null}
            {message.response.retrieval?.fallback ? <p role="status">Azure AI is unavailable. Showing Keyword Search results.</p> : null}
            {message.response.retrieval?.status === 'partial' ? <p role="status">Keyword Search is unavailable. These results cover Azure AI only.</p> : null}
            <div className="home-chat__citations">{message.response.citations.map((citation, index) => <RagCitationCard
              key={index} citation={citation} number={index + 1}
              task={message.tasks?.find(task => task.projectId === citation.project_id && task.taskNo === citation.task_no)}
            />)}</div>
          </> : null}
        </article>)}
      </div>
      <form className="home-chat__composer" onSubmit={event => { event.preventDefault(); void submitQuestion() }}>
        <label htmlFor="home-chat-question">Question</label>
        <textarea ref={composer} id="home-chat-question" rows={3} value={input} onChange={event => setInput(event.target.value)} placeholder="Ask about the work…"
          onKeyDown={event => {
            if (event.key === 'Enter' && !event.shiftKey && !event.altKey && !event.ctrlKey && !event.metaKey && !event.nativeEvent.isComposing) {
              event.preventDefault()
              void submitQuestion()
            }
          }} />
        <div className="home-chat__composer-actions"><small>Each question is searched independently.{(matches || pending) ? <button className="home-chat__show-all" type="button" onClick={() => showAll()}>Show all work</button> : null}</small><button type="submit" disabled={pending || !input.trim()}>Ask</button></div>
      </form>
    </section>
    <section className="home-chat-results" id="home-panel-results" role={narrow ? 'tabpanel' : 'region'} aria-labelledby={narrow ? 'home-tab-results' : undefined} aria-label={narrow ? undefined : 'Work results'} hidden={narrow && tab !== 'results'} tabIndex={0} ref={results}>
      {pending ? <p className="home-chat-results__loading" role="status">Finding relevant work… Current results stay visible.</p> : null}
      {matches ? <>
        <p className="home-work-grid__status-message" role="status">{matches.tasks.length} matching Tasks for {matches.question}</p>
        <div className="home-chat-results__grid">{matches.tasks.map((task, index) => <HomeWorkTaskCard key={task.projectId + ':' + task.taskNo} instanceIndex={index} task={task} newTab resultLabel={matches.labels.get(task.projectId + ':' + task.taskNo)} />)}</div>
        {!matches.tasks.length ? <div className="home-chat-results__empty"><h2>{matches.incomplete ? 'Search incomplete' : 'No matching Tasks'}</h2><p>Try a broader question or explore all work.</p><button type="button" onClick={() => showAll()}>Show all work</button></div> : null}
        {matches.incomplete ? <p role="status">Some results could not be retrieved or displayed. The available Tasks are shown.</p> : null}
        <p className="home-chat-results__end">End of results · {matches.tasks.length} Tasks</p>
      </> : <div className="home-chat-results__grid"><TaskPageCards browsing={browsing} newTab scrollRoot={results} /></div>}
    </section>
  </div></>
}
