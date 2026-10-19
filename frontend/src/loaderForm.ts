import type {
  LoaderBlockType,
  LoaderContentBlock,
  LoaderFormState,
  LoaderMediaItem,
  LoaderOptions,
} from './types/loader'

export const BLOCK_TYPES: Array<{ value: LoaderBlockType; label: string }> = [
  { value: 'single-text', label: 'Text only' },
  { value: 'single-image', label: 'Single image' },
  { value: 'two-images', label: 'Two images' },
  { value: 'three-images', label: 'Three images' },
  { value: 'four-images', label: 'Four images' },
  { value: 'one-image-one-text-right', label: 'Landscape image right + text' },
  { value: 'one-image-one-text-left', label: 'Landscape image left + text' },
  { value: 'one-image-one-text-portrait-right', label: 'Portrait image right + text' },
  { value: 'one-image-one-text-portrait-left', label: 'Portrait image left + text' },
  { value: 'single-video', label: 'Single video' },
]

export const INITIAL_LOADER_FORM: LoaderFormState = {
  projectMode: 'existing',
  projectSelect: '',
  projectCode: '',
  projectName: '',
  projectYear: '',
  projectClient: '',
  projectCollaborators: '',
  projectConfidential: true,
  taskName: '',
  taskYear: '',
  visibilityId: '',
  categoryId: '',
  enableRag: false,
  selectedPeople: [],
  thumbnail: null,
  contentType: 'upload_new',
  externalLink: '',
  blocks: [],
}

let fallbackIdCounter = 0

export function applyLoaderOptionDefaults(
  current: LoaderFormState,
  options: LoaderOptions,
): LoaderFormState {
  return {
    ...current,
    projectSelect: current.projectSelect || options.projects[0]?.projectId || '',
    visibilityId: current.visibilityId || String(options.visibility[0]?.visibilityId ?? ''),
    categoryId: current.categoryId || String(options.categories[0]?.categoryId ?? ''),
  }
}


export function hydrateLoaderDraftPayload(
  payload: Partial<LoaderFormState>,
  options: LoaderOptions,
): LoaderFormState {
  const hydrated: LoaderFormState = {
    ...INITIAL_LOADER_FORM,
    ...payload,
    enableRag: Boolean(payload.enableRag),
    selectedPeople: Array.isArray(payload.selectedPeople) ? payload.selectedPeople : [],
    thumbnail: null,
    draftThumbnail: draftMediaFromPayload(payload.thumbnail),
    productionThumbnail: productionMediaFromPayload(payload.thumbnail),
    blocks: Array.isArray(payload.blocks) ? payload.blocks.map(hydrateLoaderBlock) : [],
    projectContext: payload.projectContext,
  }

  return applyLoaderOptionDefaults(hydrated, options)
}

export function updateLoaderField<Key extends keyof LoaderFormState>(
  current: LoaderFormState,
  key: Key,
  value: LoaderFormState[Key],
): LoaderFormState {
  return { ...current, [key]: value }
}

export function addLoaderBlock(current: LoaderFormState, type: LoaderBlockType): LoaderFormState {
  return {
    ...current,
    blocks: [...current.blocks, createLoaderBlock(type)],
  }
}

export function removeLoaderBlock(current: LoaderFormState, blockId: string): LoaderFormState {
  return {
    ...current,
    blocks: current.blocks.filter((block) => block.id !== blockId),
  }
}

export function moveLoaderBlock(
  current: LoaderFormState,
  blockId: string,
  direction: -1 | 1,
): LoaderFormState {
  const index = current.blocks.findIndex((block) => block.id === blockId)
  const nextIndex = index + direction

  if (index < 0 || nextIndex < 0 || nextIndex >= current.blocks.length) {
    return current
  }

  const blocks = [...current.blocks]
  const [block] = blocks.splice(index, 1)
  blocks.splice(nextIndex, 0, block)
  return { ...current, blocks }
}

export function replaceLoaderBlock(
  current: LoaderFormState,
  blockId: string,
  nextBlock: LoaderContentBlock,
): LoaderFormState {
  return {
    ...current,
    blocks: current.blocks.map((block) => (block.id === blockId ? nextBlock : block)),
  }
}

export function addLoaderPerson(current: LoaderFormState, userId: number): LoaderFormState {
  if (current.selectedPeople.includes(userId)) {
    return current
  }

  return { ...current, selectedPeople: [...current.selectedPeople, userId] }
}

export function removeLoaderPerson(current: LoaderFormState, userId: number): LoaderFormState {
  return {
    ...current,
    selectedPeople: current.selectedPeople.filter((selectedId) => selectedId !== userId),
  }
}

export function createLoaderBlock(type: LoaderBlockType): LoaderContentBlock {
  return {
    id: createId(),
    type,
    texts: createTexts(type),
    images: Array.from({ length: imageCountForType(type) }, () => createMediaItem()),
    videos: Array.from({ length: type === 'single-video' ? 1 : 0 }, () => createMediaItem()),
  }
}

export function validateLoaderForm(
  form: LoaderFormState,
  options: LoaderOptions,
  forPreview: boolean,
): string | null {
  if (form.projectMode === 'existing' && !form.projectSelect) {
    return 'Select a project.'
  }

  if (form.projectMode === 'new') {
    if (!form.projectCode.trim() || !form.projectName.trim() || !form.projectYear.trim()) {
      return 'Project code, name, and year are required for new projects.'
    }

    if (options.projects.some((project) => project.projectId === form.projectCode.trim())) {
      return 'That project code already exists.'
    }
  }

  if (!form.taskName.trim() || !form.taskYear.trim() || !form.visibilityId || !form.categoryId) {
    return 'Task name, year, visibility, and category are required.'
  }

  if (form.selectedPeople.length === 0) {
    return 'Select at least one team member.'
  }

  if (!forPreview && !form.thumbnail && !form.draftThumbnail && !form.productionThumbnail) {
    return 'Thumbnail image is required before submitting.'
  }

  if (form.contentType === 'link_page') {
    return form.externalLink.trim() ? null : 'External link is required for linked content.'
  }

  if (form.blocks.length === 0) {
    return 'Add at least one content block.'
  }

  return null
}



function draftMediaFromPayload(value: unknown) {
  if (!value || typeof value !== 'object' || !('draftMedia' in value)) {
    return undefined
  }

  const draftMedia = value.draftMedia
  return draftMedia && typeof draftMedia === 'object' ? draftMedia as LoaderFormState['draftThumbnail'] : undefined
}

function productionMediaFromPayload(value: unknown) {
  if (!value || typeof value !== 'object' || !('productionMedia' in value)) {
    return undefined
  }

  const productionMedia = value.productionMedia
  return productionMedia && typeof productionMedia === 'object' ? productionMedia as LoaderMediaItem['productionMedia'] : undefined
}

function hydrateLoaderBlock(block: LoaderContentBlock): LoaderContentBlock {
  return {
    id: block.id || createId(),
    type: block.type,
    texts: Array.isArray(block.texts) ? block.texts : [],
    images: Array.isArray(block.images) ? block.images.map(hydrateLoaderMediaItem) : [],
    videos: Array.isArray(block.videos) ? block.videos.map(hydrateLoaderMediaItem) : [],
  }
}

function hydrateLoaderMediaItem(item: LoaderMediaItem): LoaderMediaItem {
  return {
    id: item.id || createId(),
    file: null,
    caption: item.caption || '',
    draftMedia: item.draftMedia,
    productionMedia: item.productionMedia,
  }
}

function createTexts(type: LoaderBlockType): string[] {
  if (
    type === 'single-text' ||
    type === 'one-image-one-text-right' ||
    type === 'one-image-one-text-left' ||
    type === 'one-image-one-text-portrait-right' ||
    type === 'one-image-one-text-portrait-left'
  ) {
    return ['']
  }

  return []
}

function imageCountForType(type: LoaderBlockType): number {
  if (type === 'single-image') {
    return 1
  }

  if (type === 'two-images') {
    return 2
  }

  if (type === 'three-images') {
    return 3
  }

  if (type === 'four-images') {
    return 4
  }

  if (
    type === 'one-image-one-text-right' ||
    type === 'one-image-one-text-left' ||
    type === 'one-image-one-text-portrait-right' ||
    type === 'one-image-one-text-portrait-left'
  ) {
    return 1
  }

  return 0
}

function createMediaItem(): LoaderMediaItem {
  return {
    id: createId(),
    file: null,
    caption: '',
  }
}

function createId() {
  if (typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }

  fallbackIdCounter += 1
  const bytes = new Uint32Array(2)
  crypto.getRandomValues?.(bytes)
  const randomPart =
    bytes[0] || bytes[1]
      ? `${bytes[0].toString(36)}-${bytes[1].toString(36)}`
      : Math.random().toString(36).slice(2)

  return `loader-${Date.now().toString(36)}-${fallbackIdCounter.toString(36)}-${randomPart}`
}
