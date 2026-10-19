import type {
  LoaderCreatedTaskResponse,
  LoaderDraft,
  LoaderDraftsResponse,
  LoaderContentBlock,
  LoaderMediaItem,
  LoaderFormState,
  LoaderOptions,
  LoaderPreviewPayload,
  LoaderTaskOption,
  LoaderTasksResponse,
} from '../types/loader'
import { prepareCompressedLoaderForm, type CompressionSummary } from './loaderImageCompression'

export interface LoaderPreviewResult {
  compressionSummary: CompressionSummary
  payload: LoaderPreviewPayload
}

export interface LoaderTaskResult {
  compressionSummary: CompressionSummary
  payload: LoaderCreatedTaskResponse
}

type LoaderDraftPayload = Omit<LoaderFormState, 'thumbnail' | 'draftThumbnail' | 'blocks'> & {
  thumbnail: DraftFilePayload | null
  blocks: Array<Omit<LoaderContentBlock, 'images' | 'videos'> & {
    images: DraftMediaPayload[]
    videos: DraftMediaPayload[]
  }>
}

interface DraftMediaPayload {
  id: string
  caption: string
  draftMedia?: unknown
  productionMedia?: unknown
  draftMediaField?: string
}

interface DraftFilePayload {
  draftMedia?: unknown
  productionMedia?: unknown
  draftMediaField?: string
}

export const LOADER_PASSWORD_STORAGE_KEY = 'design-atlas-loader-password'
export const LOADER_PREVIEW_STORAGE_KEY = 'design-atlas-loader-preview'

function loaderHeaders(password: string) {
  return {
    Accept: 'application/json',
    'X-Loader-Password': password,
  }
}

export async function fetchLoaderOptions(
  password: string,
  signal?: AbortSignal,
): Promise<LoaderOptions> {
  const response = await fetch('/api/loader/options', {
    headers: loaderHeaders(password),
    signal,
  })

  if (response.status === 401) {
    throw new Error('The loader password was not accepted.')
  }

  if (!response.ok) {
    throw new Error(`Could not load loader options (${response.status})`)
  }

  return response.json() as Promise<LoaderOptions>
}

export async function fetchLoaderTasks(
  password: string,
  query = '',
  signal?: AbortSignal,
): Promise<LoaderTaskOption[]> {
  const params = new URLSearchParams()
  if (query.trim()) {
    params.set('query', query.trim())
  }
  const response = await fetch(`/api/loader/tasks${params.size ? `?${params}` : ''}`, {
    headers: loaderHeaders(password),
    signal,
  })

  const data = await parseLoaderResponse<LoaderTasksResponse>(response, 'Could not load production tasks')
  return data.tasks
}

export async function openLoaderEditDraft(
  task: LoaderTaskOption,
  password: string,
): Promise<LoaderDraft> {
  const response = await fetch(`/api/loader/tasks/${encodeURIComponent(task.projectId)}/${task.taskNo}/draft`, {
    method: 'POST',
    headers: loaderHeaders(password),
  })

  return parseLoaderResponse<LoaderDraft>(response, 'Could not open edit draft')
}

export async function deleteLoaderTask(
  task: LoaderTaskOption,
  password: string,
  confirmationName: string,
): Promise<{ projectId: string; taskNo: number; deleted: boolean }> {
  const response = await fetch(`/api/loader/tasks/${encodeURIComponent(task.projectId)}/${task.taskNo}`, {
    method: 'DELETE',
    headers: {
      ...loaderHeaders(password),
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ confirmationName }),
  })

  return parseLoaderResponse<{ projectId: string; taskNo: number; deleted: boolean }>(response, 'Could not delete task')
}

export async function fetchLoaderDrafts(
  password: string,
  signal?: AbortSignal,
): Promise<LoaderDraft[]> {
  const response = await fetch('/api/loader/drafts', {
    headers: loaderHeaders(password),
    signal,
  })

  const data = await parseLoaderResponse<LoaderDraftsResponse>(response, 'Could not load drafts')
  return data.drafts
}

export async function saveLoaderDraft(
  state: LoaderFormState,
  password: string,
  draftId?: number,
  intent = 'create_task',
): Promise<LoaderDraft> {
  const draftForm = serializeLoaderDraftForm(state, intent)
  const response = await fetch(draftId ? `/api/loader/drafts/${draftId}` : '/api/loader/drafts', {
    method: draftId ? 'PUT' : 'POST',
    headers: loaderHeaders(password),
    body: draftForm,
  })

  return parseLoaderResponse<LoaderDraft>(response, 'Could not save draft')
}

function serializeLoaderDraftForm(state: LoaderFormState, intent: string): FormData {
  const formData = new FormData()
  const payload = serializeLoaderDraftPayload(state, formData)
  formData.append('intent', intent)
  formData.append('title', state.taskName.trim() || state.projectName.trim() || state.projectCode.trim() || 'Untitled draft')
  formData.append('payload', JSON.stringify(payload))
  return formData
}

function serializeLoaderDraftPayload(state: LoaderFormState, formData: FormData): LoaderDraftPayload {
  let mediaCounter = 0
  const { thumbnail, draftThumbnail, productionThumbnail, blocks, ...draftState } = state

  const thumbnailPayload: DraftFilePayload | null = (() => {
    if (thumbnail) {
      formData.append('draft-thumbnail', thumbnail)
      return { draftMediaField: 'draft-thumbnail' }
    }

    if (draftThumbnail) {
      return { draftMedia: draftThumbnail }
    }

    return productionThumbnail ? { productionMedia: productionThumbnail } : null
  })()

  const nextMediaPayload = (item: LoaderMediaItem): DraftMediaPayload => {
    const payload: DraftMediaPayload = {
      id: item.id,
      caption: item.caption,
      draftMedia: item.draftMedia,
      productionMedia: item.productionMedia,
    }

    if (item.file) {
      const fieldName = `draft-media-${mediaCounter}`
      mediaCounter += 1
      payload.draftMediaField = fieldName
      delete payload.draftMedia
      delete payload.productionMedia
      formData.append(fieldName, item.file)
    }

    if (!payload.draftMedia) {
      delete payload.draftMedia
    }
    if (!payload.productionMedia) {
      delete payload.productionMedia
    }

    return payload
  }

  return {
    ...draftState,
    thumbnail: thumbnailPayload,
    blocks: state.contentType === 'upload_new'
      ? blocks.map((block) => ({
          ...block,
          images: block.images.map(nextMediaPayload),
          videos: block.videos.map(nextMediaPayload),
        }))
      : [],
  }
}

export async function discardLoaderDraft(
  draftId: number,
  password: string,
): Promise<LoaderDraft> {
  const response = await fetch(`/api/loader/drafts/${draftId}/discard`, {
    method: 'POST',
    headers: loaderHeaders(password),
  })

  return parseLoaderResponse<LoaderDraft>(response, 'Could not discard draft')
}

export async function publishLoaderDraft(
  draftId: number,
  password: string,
): Promise<LoaderCreatedTaskResponse> {
  const response = await fetch(`/api/loader/drafts/${draftId}/publish`, {
    method: 'POST',
    headers: loaderHeaders(password),
  })

  return parseLoaderResponse<LoaderCreatedTaskResponse>(response, 'Could not publish draft')
}

export async function submitLoaderDraftPreview(
  draftId: number,
  password: string,
): Promise<LoaderPreviewResult> {
  const response = await fetch(`/api/loader/drafts/${draftId}/preview`, {
    method: 'POST',
    headers: loaderHeaders(password),
  })

  return {
    compressionSummary: { imagesConsidered: 0, imagesCompressed: 0, originalTotalBytes: 0, compressedTotalBytes: 0, skippedCount: 0, failedCount: 0 },
    payload: await parseLoaderResponse<LoaderPreviewPayload>(response, 'Could not generate preview'),
  }
}

export async function submitLoaderPreview(
  state: LoaderFormState,
  password: string,
): Promise<LoaderPreviewResult> {
  const prepared = await prepareCompressedLoaderForm(state)
  const response = await fetch('/api/preview', {
    method: 'POST',
    headers: loaderHeaders(password),
    body: prepared.formData,
  })

  return {
    compressionSummary: prepared.compressionSummary,
    payload: await parseLoaderResponse<LoaderPreviewPayload>(response, 'Could not generate preview'),
  }
}

export async function submitLoaderTask(
  state: LoaderFormState,
  password: string,
): Promise<LoaderTaskResult> {
  const prepared = await prepareCompressedLoaderForm(state)
  const response = await fetch('/api/tasks', {
    method: 'POST',
    headers: loaderHeaders(password),
    body: prepared.formData,
  })

  return {
    compressionSummary: prepared.compressionSummary,
    payload: await parseLoaderResponse<LoaderCreatedTaskResponse>(response, 'Could not submit task'),
  }
}

export function serializeLoaderForm(state: LoaderFormState): FormData {
  const formData = new FormData()
  const projectSelect = state.projectMode === 'new' ? 'new' : state.projectSelect

  appendText(formData, 'project_select', projectSelect)
  appendText(formData, 'code', state.projectCode)
  appendText(formData, 'name', state.projectName)
  appendText(formData, 'year', state.projectYear)
  appendText(formData, 'client', state.projectClient)
  appendText(formData, 'collaborators', state.projectCollaborators)
  appendText(formData, 'confidential', state.projectConfidential ? 'true' : 'false')
  appendText(formData, 'task_name', state.taskName)
  appendText(formData, 'task_year', state.taskYear)
  appendText(formData, 'visibility_id', state.visibilityId)
  appendText(formData, 'category_id', state.categoryId)
  appendText(formData, 'external_link', state.externalLink)
  appendText(formData, 'enable_rag', state.enableRag ? 'true' : 'false')
  appendText(formData, 'content_type', state.contentType)

  for (const personId of state.selectedPeople) {
    appendText(formData, 'person_ids', String(personId))
  }

  if (state.thumbnail) {
    formData.append('thumbnail', state.thumbnail)
  }

  if (state.contentType === 'upload_new') {
    state.blocks.forEach((block, blockIndex) => appendBlock(formData, block, blockIndex))
  }

  return formData
}

async function parseLoaderResponse<T>(response: Response, fallbackMessage: string): Promise<T> {
  const data: unknown = await response.json().catch(() => null)

  if (response.status === 401) {
    throw new Error('The loader password was not accepted.')
  }

  if (!response.ok) {
    const message =
      typeof data === 'object' &&
      data !== null &&
      'message' in data &&
      typeof data.message === 'string'
        ? data.message
        : `${fallbackMessage} (${response.status})`
    throw new Error(message)
  }

  return data as T
}

function appendBlock(formData: FormData, block: LoaderContentBlock, blockIndex: number) {
  appendText(formData, `blocks[${blockIndex}][blockID]`, String(blockIndex))
  appendText(formData, `blocks[${blockIndex}][blockType]`, block.type)

  block.texts.forEach((text, textIndex) => {
    appendText(formData, `blocks[${blockIndex}][texts][${textIndex}][content]`, text)
  })

  block.images.forEach((image, imageIndex) => {
    appendText(
      formData,
      `blocks[${blockIndex}][images][${imageIndex}][caption]`,
      image.caption,
    )

    if (image.file) {
      formData.append(`blocks[${blockIndex}][images][${imageIndex}][file]`, image.file)
    }
  })

  block.videos.forEach((video, videoIndex) => {
    appendText(
      formData,
      `blocks[${blockIndex}][videos][${videoIndex}][caption]`,
      video.caption,
    )

    if (video.file) {
      formData.append(`blocks[${blockIndex}][videos][${videoIndex}][file]`, video.file)
    }
  })
}

function appendText(formData: FormData, key: string, value: string) {
  formData.append(key, value)
}
