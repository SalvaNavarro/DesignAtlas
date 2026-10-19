import { useEffect, useRef, type RefObject } from 'react'
import type { TaskBrowsing } from '../hooks/useTaskPages'
import { HomeWorkTaskCard } from './HomeWorkGrid'

export function TaskPageCards({ browsing, newTab = false, scrollRoot }: {
  browsing: TaskBrowsing
  newTab?: boolean
  scrollRoot?: RefObject<HTMLElement | null>
}) {
  const sentinel = useRef<HTMLDivElement>(null)
  const { status, tasks, error, hasMore, loadingMore, capped, load } = browsing
  const canLoad = status === 'loaded' && hasMore && !error
  const observed = typeof IntersectionObserver !== 'undefined'
  useEffect(() => {
    if (!canLoad || !observed || !sentinel.current) return
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) void load()
    }, { root: scrollRoot?.current ?? null, rootMargin: '640px 0px' })
    observer.observe(sentinel.current)
    return () => observer.disconnect()
  }, [canLoad, observed, load, scrollRoot])
  if (status === 'idle' || status === 'loading') return <LoadingCards />
  return <>
    {tasks.map((task, index) => <HomeWorkTaskCard key={task.projectId + ':' + task.taskNo} instanceIndex={index} task={task} newTab={newTab} />)}
    {error ? <article className="home-work-state-card" aria-live="polite">
      <h2>{status === 'error' ? 'Projects could not be loaded' : 'More work could not be loaded'}</h2><p>{error}</p>
      <button type="button" onClick={() => void load()}>Retry</button>
    </article> : null}
    {status === 'loaded' && !tasks.length ? <article className="home-work-state-card">
      <h2>Nothing found</h2><p>Projects will appear here once they have been added to the database.</p>
    </article> : null}
    {loadingMore ? <LoadingCards count={4} label="Loading more tasks" /> : null}
    {canLoad && observed ? <div ref={sentinel} className="home-work-grid__sentinel" aria-hidden="true" /> : null}
    {canLoad && !observed ? <div className="home-work-grid__load-more"><button type="button" onClick={() => void load()}>Load more</button></div> : null}
    {status === 'loaded' && tasks.length > 0 && !hasMore ? <p className="home-work-grid__status-message" role="status">
      {capped ? 'Showing the first 120 Tasks.' : 'All work loaded.'}
    </p> : null}
  </>
}
function LoadingCards({ count = 6, label = 'Loading tasks' }: { count?: number; label?: string }) {
  return <>{Array.from({ length: count }, (_, index) => <article key={index} aria-label={index === 0 ? label : undefined} className="home-work-card home-work-card--skeleton"><div className="home-work-card__skeleton-line" /></article>)}</>
}
