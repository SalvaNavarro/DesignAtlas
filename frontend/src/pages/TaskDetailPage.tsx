import { useCallback, useEffect, useState } from 'react'
import { fetchTaskDetail } from '../api/tasks'
import { ContentBlocksRenderer } from '../components/ContentBlocksRenderer'
import { Header } from '../components/Header'
import type { TaskDetail } from '../types/task'
import { findCitationTarget } from '../utils/citationNavigation'
import './TaskDetailPage.css'

type LoadingState = 'idle' | 'loading' | 'loaded' | 'error'

interface TaskDetailPageProps {
  projectId: string
  taskNo: number
}

export function TaskDetailPage({ projectId, taskNo }: TaskDetailPageProps) {
  const [missingCitation, setMissingCitation] = useState(false)
  const [task, setTask] = useState<TaskDetail | null>(null)
  const [status, setStatus] = useState<LoadingState>('idle')
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  const loadTask = useCallback(
    async (signal?: AbortSignal) => {
      setStatus('loading')
      setErrorMessage(null)

      try {
        const nextTask = await fetchTaskDetail(projectId, taskNo, signal)
        setTask(nextTask)
        setStatus('loaded')
      } catch (error) {
        if (error instanceof DOMException && error.name === 'AbortError') {
          return
        }

        setStatus('error')
        setErrorMessage(error instanceof Error ? error.message : 'Could not load task.')
      }
    },
    [projectId, taskNo],
  )

  useEffect(() => {
    const controller = new AbortController()
    void loadTask(controller.signal)

    return () => controller.abort()
  }, [loadTask])

  useEffect(() => {
    if (status === 'loaded' && task && task.content.length === 0 && task.externalLink) {
      window.location.assign(task.externalLink)
    }
  }, [status, task])

  useEffect(() => {
    if (status !== 'loaded' || !task || (task.content.length === 0 && task.externalLink)) return
    let highlighted: HTMLElement | null = null
    let timer: ReturnType<typeof setTimeout> | undefined
    const navigate = () => {
      highlighted?.classList.remove('citation-highlight')
      clearTimeout(timer)
      const target = findCitationTarget(window.location.hash)
      setMissingCitation(target.requested && !target.element)
      if (!target.element) return
      highlighted = target.element
      // Reveal blocks immediately so their entrance animation does not hide the destination.
      highlighted.closest('.reveal-block')?.setAttribute('data-visible', 'true')
      highlighted.scrollIntoView({ block: 'center', behavior: 'instant' })
      highlighted.classList.add('citation-highlight')
      timer = setTimeout(() => highlighted?.classList.remove('citation-highlight'), 4000)
    }
    navigate()
    window.addEventListener('hashchange', navigate)
    return () => {
      window.removeEventListener('hashchange', navigate)
      clearTimeout(timer)
      highlighted?.classList.remove('citation-highlight')
    }
  }, [status, task])

  const hasRenderableContent = Boolean(task && task.content.length > 0)
  const isRedirectingExternally = Boolean(
    status === 'loaded' && task && task.content.length === 0 && task.externalLink,
  )
  const isUnavailable = Boolean(
    status === 'loaded' && task && task.content.length === 0 && !task.externalLink,
  )

  return (
    <main className="task-detail-page">
      {/* <a className="task-detail-page__back-link" href="/" onClick={handleInternalNavigation('/')}>
        Back
      </a> */}

      {missingCitation ? <p className="task-detail-page__citation-status" role="status">The cited passage could not be located.</p> : null}

      {!hasRenderableContent ? <Header /> : null}

      {status === 'loading' || status === 'idle' ? (
        <section className="task-detail-page__state" aria-live="polite">
          <p>Loading content...</p>
        </section>
      ) : null}

      {status === 'error' ? (
        <section className="task-detail-page__state" aria-live="polite">
          <h1>Content could not be loaded</h1>
          <p>{errorMessage}</p>
          <button type="button" onClick={() => void loadTask()}>
            Retry
          </button>
        </section>
      ) : null}

      {isRedirectingExternally ? (
        <section className="task-detail-page__state" aria-live="polite">
          <h1>Opening external project</h1>
          <p>This content is available on an external project page.</p>
        </section>
      ) : null}

      {isUnavailable ? (
        <section className="task-detail-page__state" aria-live="polite">
          <h1>Content unavailable</h1>
          <p>This page does not have local content or an external project link.</p>
        </section>
      ) : null}

      {hasRenderableContent && task ? (
        <>
          <div id="rag-task-details">
            <Header
              meta={
                <dl>
                  <div>
                    <dt>Project</dt>
                    <dd>{task.project.projectId}</dd>
                  </div>
                  {/* <div>
                    <dt>Year</dt>
                    <dd>{task.taskYear}</dd>
                  </div> */}
                  {task.category ? (
                    <div>
                      <dt>Category</dt>
                      <dd>{task.category.name}</dd>
                    </div>
                  ) : null}
                </dl>
              }
              title={task.name}
              variant="detail"
            />
          </div>

          <ContentBlocksRenderer blocks={task.content} taskName={task.name} />
        </>
      ) : null}

    </main>
  )
}
