import { useCallback, useEffect, useRef, useState } from 'react'
import { fetchTaskPage } from '../api/tasks'
import type { TaskCard } from '../types/task'

const PAGE_SIZE = 24
const CARD_LIMIT = 120
interface BrowsingState {
  tasks: TaskCard[]
  status: 'idle' | 'loading' | 'loaded' | 'error'
  error: string | null
  loadingMore: boolean
  hasMore: boolean
  offset: number
  capped: boolean
}
const emptyState = (): BrowsingState => ({ tasks: [], status: 'idle', error: null, loadingMore: false, hasMore: false, offset: 0, capped: false })

/** A pausable Task Page snapshot; cancelled requests never write into a later view. */
export function useTaskPages(categoryId: number | null, active: boolean, resetKey = 0) {
  const [state, setState] = useState(emptyState)
  const snapshot = useRef(state)
  const controller = useRef<AbortController | null>(null)
  const enabled = useRef(active)
  const identity = useRef({ categoryId, resetKey })
  enabled.current = active
  const publish = useCallback((next: BrowsingState) => { snapshot.current = next; setState(next) }, [])
  const load = useCallback(async () => {
    const current = snapshot.current
    if (!enabled.current || controller.current || (current.status === 'loaded' && !current.hasMore)) return
    const initial = current.status !== 'loaded'
    const request = new AbortController()
    controller.current = request
    publish({ ...current, status: initial ? 'loading' : 'loaded', loadingMore: !initial, error: null })
    try {
      const page = await fetchTaskPage({
        limit: Math.min(PAGE_SIZE, CARD_LIMIT - current.tasks.length),
        offset: initial ? 0 : current.offset,
        ...(categoryId === null ? {} : { categoryId }),
      }, request.signal)
      if (request.signal.aborted || controller.current !== request) return
      const previous = initial ? [] : current.tasks
      const tasks = [...new Map([...previous, ...page.tasks].map(task => [task.projectId + ':' + task.taskNo, task])).values()].slice(0, CARD_LIMIT)
      const capped = page.hasMore && tasks.length >= CARD_LIMIT
      publish({ tasks, status: 'loaded', error: null, loadingMore: false, hasMore: page.hasMore && !capped && page.tasks.length > 0, offset: page.offset + page.tasks.length, capped })
    } catch (error) {
      if (request.signal.aborted || controller.current !== request) return
      publish({ ...current, status: initial ? 'error' : 'loaded', loadingMore: false, error: error instanceof Error ? error.message : 'Could not load tasks.' })
    } finally {
      if (controller.current === request) controller.current = null
    }
  }, [categoryId, publish])
  useEffect(() => {
    if (identity.current.categoryId !== categoryId || identity.current.resetKey !== resetKey) {
      identity.current = { categoryId, resetKey }
      snapshot.current = emptyState()
    }
    setState(snapshot.current)
    if (active && snapshot.current.status === 'idle') void load()
    return () => {
      controller.current?.abort()
      controller.current = null
      snapshot.current = { ...snapshot.current, status: snapshot.current.status === 'loading' ? 'idle' : snapshot.current.status, loadingMore: false }
    }
  }, [active, categoryId, resetKey, load])
  return { ...state, load }
}
export type TaskBrowsing = ReturnType<typeof useTaskPages>
