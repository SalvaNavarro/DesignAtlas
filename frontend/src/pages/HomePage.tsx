import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { fetchTaskCategories } from '../api/tasks'
import { Header } from '../components/Header'
import { HomeWorkGrid } from '../components/HomeWorkGrid'
import { TaskPageCards } from '../components/TaskPageCards'
import { useTaskPages } from '../hooks/useTaskPages'
import { HomeChat } from './HomeChat'
import type { TaskCategory } from '../types/task'
import './HomePage.css'
import './HomeChat.css'

function readHomeLocation() {
  const params = new URLSearchParams(window.location.search)
  const category = Number(params.get('category'))
  return {
    categoryId: Number.isSafeInteger(category) && category > 0 ? category : null,
    chatOpen: params.get('view') === 'chat',
  }
}

export function HomePage() {
  const [categories, setCategories] = useState<TaskCategory[]>([])
  const [{ categoryId, chatOpen }, setLocation] = useState(readHomeLocation)
  const [chatStarted, setChatStarted] = useState(chatOpen)
  const browsing = useTaskPages(categoryId, !chatOpen)
  const browseScroll = useRef(0)
  const entry = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const previousRestoration = window.history.scrollRestoration
    window.history.scrollRestoration = 'manual'
    return () => { window.history.scrollRestoration = previousRestoration }
  }, [])
  useEffect(() => {
    const syncLocation = () => {
      if (window.location.pathname !== '/') return
      const next = readHomeLocation()
      if (next.chatOpen) {
        if (!chatOpen) browseScroll.current = window.scrollY
        setChatStarted(true)
      }
      setLocation(next)
    }
    window.addEventListener('popstate', syncLocation)
    return () => window.removeEventListener('popstate', syncLocation)
  }, [chatOpen])
  function changeView(nextCategory: number | null, nextChat: boolean, replace = false) {
    const url = new URL(window.location.href)
    if (nextCategory === null) url.searchParams.delete('category')
    else url.searchParams.set('category', String(nextCategory))
    if (nextChat) url.searchParams.set('view', 'chat')
    else url.searchParams.delete('view')
    if (url.href === window.location.href) return
    // Only chat entries created from browsing may safely navigate Back.
    const state = nextChat ? { homeChatFromBrowse: true } : null
    if (replace) window.history.replaceState(state, '', url)
    else window.history.pushState(state, '', url)
    window.dispatchEvent(new PopStateEvent('popstate'))
  }
  function backToBrowsing() {
    if (window.history.state?.homeChatFromBrowse === true) window.history.back()
    else changeView(categoryId, false, true)
  }
  useEffect(() => {
    const controller = new AbortController()
    fetchTaskCategories(controller.signal).then(next => {
      if (!controller.signal.aborted) setCategories(next)
    }).catch(() => {})
    return () => controller.abort()
  }, [])
  useLayoutEffect(() => {
    window.scrollTo(0, chatOpen ? 0 : browseScroll.current)
    if (!chatOpen && chatStarted) entry.current?.focus({ preventScroll: true })
  }, [chatOpen, chatStarted])
  return <main className={'home-page' + (chatOpen ? ' home-page--chat' : '')}>
    <Header variant="home" onHomeNavigate={() => {
      browseScroll.current = 0
      window.scrollTo(0, 0)
    }} />
    {!chatOpen ? <HomeWorkGrid controls={<>
      <button ref={entry} type="button" className="home-chat-entry" onClick={() => changeView(categoryId, true)}>
        <span>Chat with the data <span className="home-chat-entry__beta">BETA</span></span>
        <svg className="home-chat-entry__arrow" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 12h16m-6-6 6 6-6 6" /></svg>
      </button>
      <label className="home-work-grid__filter-label" htmlFor="home-category-filter">Category</label>
      <select id="home-category-filter" className="home-work-grid__filter-select" value={categoryId ?? ''} onChange={event => changeView(event.target.value ? Number(event.target.value) : null, false)}>
        <option value="">All categories</option>{categories.map(category => <option key={category.categoryId} value={category.categoryId}>{category.name}</option>)}
      </select>
    </>}><TaskPageCards browsing={browsing} /></HomeWorkGrid> : null}
    {chatStarted ? <HomeChat active={chatOpen} onBack={backToBrowsing} /> : null}
  </main>
}
