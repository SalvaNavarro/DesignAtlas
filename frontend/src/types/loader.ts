import type { ContentBlock } from './task'

export type LoaderBlockType =
  | 'single-text'
  | 'single-image'
  | 'two-images'
  | 'three-images'
  | 'four-images'
  | 'one-image-one-text-right'
  | 'one-image-one-text-left'
  | 'one-image-one-text-portrait-right'
  | 'one-image-one-text-portrait-left'
  | 'single-video'

export type LoaderContentType = 'upload_new' | 'link_page'
export type LoaderProjectMode = 'existing' | 'new'

export interface LoaderProjectOption {
  projectId: string
  name: string
  year: number
  client?: string | null
  collaborators?: string | null
  confidential: boolean
}

export interface LoaderCategoryOption {
  categoryId: number
  name: string
}

export interface LoaderVisibilityOption {
  visibilityId: number
  name: string
}

export interface LoaderUserOption {
  userId: number
  name: string
  surname: string
  portrait: string
}

export interface LoaderOptions {
  projects: LoaderProjectOption[]
  categories: LoaderCategoryOption[]
  visibility: LoaderVisibilityOption[]
  users: LoaderUserOption[]
}

export interface LoaderTaskOption {
  projectId: string
  projectName: string
  taskNo: number
  taskName: string
  taskYear: number
  thumbnailUrl?: string | null
  thumbnailVideoUrl?: string | null
  thumbnailPosterUrl?: string | null
}

export interface LoaderTasksResponse {
  tasks: LoaderTaskOption[]
}

export interface LoaderDraftMedia {
  draftMediaId: number
  filename: string
  originalFilename: string
  contentType: string
  byteSize: number
  url: string
  posterUrl?: string | null
}

export interface LoaderProductionMedia {
  filename: string
  url: string
  posterUrl?: string | null
}

export interface LoaderMediaItem {
  id: string
  file: File | null
  caption: string
  draftMedia?: LoaderDraftMedia
  productionMedia?: LoaderProductionMedia
}

export interface LoaderContentBlock {
  id: string
  type: LoaderBlockType
  texts: string[]
  images: LoaderMediaItem[]
  videos: LoaderMediaItem[]
}

export interface LoaderFormState {
  projectMode: LoaderProjectMode
  projectSelect: string
  projectCode: string
  projectName: string
  projectYear: string
  projectClient: string
  projectCollaborators: string
  projectConfidential: boolean
  taskName: string
  taskYear: string
  visibilityId: string
  categoryId: string
  enableRag: boolean
  selectedPeople: number[]
  thumbnail: File | null
  draftThumbnail?: LoaderDraftMedia
  productionThumbnail?: LoaderProductionMedia
  contentType: LoaderContentType
  externalLink: string
  blocks: LoaderContentBlock[]
  projectContext?: LoaderProjectOption
}

export interface LoaderDraft {
  draftId: number
  status: string
  intent: string
  title: string
  payload: Partial<LoaderFormState>
  sourceProjectId: string | null
  sourceTaskNo: number | null
  publishedProjectId: string | null
  publishedTaskNo: number | null
  createdAt: string
  updatedAt: string
}

export interface LoaderDraftsResponse {
  drafts: LoaderDraft[]
}

export interface LoaderPreviewPayload {
  thumbnailUrl?: string | null
  thumbnailVideoUrl?: string | null
  thumbnailPosterUrl?: string | null
  previewId: string
  name: string
  summary?: string | null
  content: ContentBlock[]
}

export interface LoaderCreatedTaskResponse {
  projectId: string
  taskNo: number
  taskUrl: string
  hasLocalContent: boolean
}
