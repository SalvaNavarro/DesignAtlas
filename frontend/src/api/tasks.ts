import type {
  TaskCard,
  TaskCategoriesResponse,
  TaskCategory,
  TaskDetail,
  TaskPageRequest,
  TaskPageResponse,
  TasksResponse,
} from '../types/task'

function isTasksResponse(value: unknown): value is TasksResponse {
  return (
    typeof value === 'object' &&
    value !== null &&
    'tasks' in value &&
    Array.isArray((value as TasksResponse).tasks)
  )
}

function isTaskCategoriesResponse(value: unknown): value is TaskCategoriesResponse {
  return (
    typeof value === 'object' &&
    value !== null &&
    'categories' in value &&
    Array.isArray((value as TaskCategoriesResponse).categories)
  )
}

function isTaskPageResponse(value: unknown): value is TaskPageResponse {
  return (
    isTasksResponse(value) &&
    typeof (value as TaskPageResponse).total === 'number' &&
    typeof (value as TaskPageResponse).limit === 'number' &&
    typeof (value as TaskPageResponse).offset === 'number' &&
    typeof (value as TaskPageResponse).hasMore === 'boolean'
  )
}

function isTaskDetail(value: unknown): value is TaskDetail {
  return (
    typeof value === 'object' &&
    value !== null &&
    'projectId' in value &&
    'taskNo' in value &&
    'name' in value &&
    'content' in value &&
    Array.isArray((value as TaskDetail).content)
  )
}

export async function fetchTasks(signal?: AbortSignal): Promise<TaskCard[]> {
  const response = await fetch('/api/tasks', {
    headers: {
      Accept: 'application/json',
    },
    signal,
  })

  if (!response.ok) {
    throw new Error(`Could not load tasks (${response.status})`)
  }

  const data: unknown = await response.json()

  if (!isTasksResponse(data)) {
    throw new Error('The tasks response was not in the expected format.')
  }

  return data.tasks
}

export async function fetchTaskPage(
  request: TaskPageRequest,
  signal?: AbortSignal,
): Promise<TaskPageResponse> {
  const params = new URLSearchParams({
    limit: String(request.limit),
    offset: String(request.offset),
  })

  if (typeof request.categoryId === 'number') {
    params.set('category_id', String(request.categoryId))
  }
  const response = await fetch(`/api/tasks?${params}`, {
    headers: {
      Accept: 'application/json',
    },
    signal,
  })

  if (!response.ok) {
    throw new Error(`Could not load task page (${response.status})`)
  }

  const data: unknown = await response.json()

  if (!isTaskPageResponse(data)) {
    throw new Error('The task page response was not in the expected format.')
  }

  return data
}

export async function fetchTaskCategories(signal?: AbortSignal): Promise<TaskCategory[]> {
  const response = await fetch('/api/categories', {
    headers: {
      Accept: 'application/json',
    },
    signal,
  })

  if (!response.ok) {
    throw new Error(`Could not load categories (${response.status})`)
  }

  const data: unknown = await response.json()

  if (!isTaskCategoriesResponse(data)) {
    throw new Error('The categories response was not in the expected format.')
  }

  return data.categories
}

export async function fetchTaskDetail(
  projectId: string,
  taskNo: number,
  signal?: AbortSignal,
): Promise<TaskDetail> {
  const response = await fetch(`/api/tasks/${encodeURIComponent(projectId)}/${taskNo}`, {
    headers: {
      Accept: 'application/json',
    },
    signal,
  })

  if (response.status === 404) {
    throw new Error('Task not found.')
  }

  if (!response.ok) {
    throw new Error(`Could not load task (${response.status})`)
  }

  const data: unknown = await response.json()

  if (!isTaskDetail(data)) {
    throw new Error('The task response was not in the expected format.')
  }

  return data
}
