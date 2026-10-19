export interface TaskCard {
  projectId: string
  taskNo: number
  taskYear?: number
  name: string
  categoryId?: number | null
  categoryName?: string | null
  thumbnailUrl?: string | null
  thumbnailVideoUrl?: string | null
  thumbnailPosterUrl?: string | null
  link?: string | null
  hasLocalContent?: boolean
  projectName?: string | null
}

export interface TasksResponse {
  tasks: TaskCard[]
}

export interface TaskCategory {
  categoryId: number
  name: string
}

export interface TaskCategoriesResponse {
  categories: TaskCategory[]
}

export interface TaskPageResponse {
  tasks: TaskCard[]
  total: number
  limit: number
  offset: number
  hasMore: boolean
}

export interface TaskPageRequest {
  limit: number
  offset: number
  categoryId?: number | null
}

export type ContentBlockType =
  | 'single-text'
  | 'single-image'
  | 'two-images'
  | 'three-images'
  | 'four-images'
  | 'one-image-one-text-left'
  | 'one-image-one-text-right'
  | 'one-image-one-text-portrait-left'
  | 'one-image-one-text-portrait-right'
  | 'single-video'
  | string

export interface BlockImage {
  sourceAnchor?: string
  src: string
  caption?: string | null
}

export interface BlockVideo {
  sourceAnchor?: string
  src: string
  caption?: string | null
}

export interface ContentBlock {
  blockNo?: number
  type: ContentBlockType
  images?: string[]
  captions?: string[]
  imagesWithCaptions?: BlockImage[]
  texts?: string[]
  textAnchors?: string[]
  videosWithCaptions?: BlockVideo[]
}

export interface TaskDetail {
  projectId: string
  taskNo: number
  taskYear: number
  name: string
  thumbnailUrl?: string | null
  thumbnailVideoUrl?: string | null
  thumbnailPosterUrl?: string | null
  externalLink?: string | null
  hasLocalContent: boolean
  project: {
    projectId: string
    name: string
    year: number
    client?: string | null
    collaborators?: string | null
    confidential: boolean
  }
  category?: {
    categoryId: number
    name: string
  }
  visibility?: {
    visibilityId: number
    name: string
  }
  team?: Array<{
    userId: number
    name: string
    surname: string
    portrait: string
  }>
  content: ContentBlock[]
}
