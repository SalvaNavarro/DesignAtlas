import { afterEach, describe, expect, it, vi } from 'vitest'
import { deleteLoaderTask, saveLoaderDraft, serializeLoaderForm } from './loader'
import type { LoaderBlockType, LoaderFormState, LoaderMediaItem } from '../types/loader'

const BLOCK_TYPES: LoaderBlockType[] = [
  'single-text',
  'single-image',
  'two-images',
  'three-images',
  'four-images',
  'one-image-one-text-right',
  'one-image-one-text-left',
  'one-image-one-text-portrait-right',
  'one-image-one-text-portrait-left',
  'single-video',
]

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('serializeLoaderForm', () => {
  it.each(BLOCK_TYPES)('serializes %s block fields', (type) => {
    const formData = serializeLoaderForm(baseState({ blocks: [block(type)] }))

    expect(formData.get('blocks[0][blockID]')).toBe('0')
    expect(formData.get('blocks[0][blockType]')).toBe(type)

    if (expectsText(type)) {
      expect(formData.get('blocks[0][texts][0][content]')).toBe(`${type} text`)
    }

    for (let index = 0; index < imageCount(type); index += 1) {
      expect(formData.get(`blocks[0][images][${index}][caption]`)).toBe(`${type} image ${index + 1}`)
      expect(formData.get(`blocks[0][images][${index}][file]`)).toBeInstanceOf(File)
    }

    if (type === 'single-video') {
      expect(formData.get('blocks[0][videos][0][caption]')).toBe('single-video video 1')
      expect(formData.get('blocks[0][videos][0][file]')).toBeInstanceOf(File)
    }
  })

  it('serializes the RAG opt-in flag', () => {
    expect(serializeLoaderForm(baseState()).get('enable_rag')).toBe('false')
    expect(serializeLoaderForm(baseState({ enableRag: true })).get('enable_rag')).toBe('true')
  })

  it('serializes captions even when media files are missing', () => {
    const formData = serializeLoaderForm(
      baseState({
        blocks: [
          {
            id: 'image-block',
            type: 'single-image',
            texts: [],
            images: [media('image-only-caption', null)],
            videos: [],
          },
        ],
      }),
    )

    expect(formData.get('blocks[0][images][0][caption]')).toBe('image-only-caption')
    expect(formData.has('blocks[0][images][0][file]')).toBe(false)
  })

  it('omits local blocks when linking to an external page', () => {
    const formData = serializeLoaderForm(
      baseState({
        contentType: 'link_page',
        externalLink: 'https://example.com/case-study',
        blocks: [block('single-text')],
      }),
    )

    expect(formData.get('content_type')).toBe('link_page')
    expect(formData.get('external_link')).toBe('https://example.com/case-study')
    expect(formData.has('blocks[0][blockID]')).toBe(false)
    expect(formData.has('blocks[0][texts][0][content]')).toBe(false)
  })
})

function baseState(overrides: Partial<LoaderFormState> = {}): LoaderFormState {
  return {
    projectMode: 'existing',
    projectSelect: '0888',
    projectCode: '',
    projectName: '',
    projectYear: '',
    projectClient: '',
    projectCollaborators: '',
    projectConfidential: true,
    taskName: 'Loader task',
    taskYear: '2026',
    visibilityId: '1',
    categoryId: '1',
    enableRag: false,
    selectedPeople: [1],
    thumbnail: file('thumbnail.png', 'image/png'),
    contentType: 'upload_new',
    externalLink: '',
    blocks: [],
    ...overrides,
  }
}

function block(type: LoaderBlockType) {
  return {
    id: `${type}-block`,
    type,
    texts: expectsText(type) ? [`${type} text`] : [],
    images: Array.from({ length: imageCount(type) }, (_, index) =>
      media(`${type} image ${index + 1}`, file(`image-${index + 1}.png`, 'image/png')),
    ),
    videos:
      type === 'single-video'
        ? [media('single-video video 1', file('video.mp4', 'video/mp4'))]
        : [],
  }
}

function media(caption: string, itemFile: File | null, productionMedia?: LoaderMediaItem['productionMedia']): LoaderMediaItem {
  return {
    id: caption,
    caption,
    file: itemFile,
    productionMedia,
  }
}

function file(name: string, type: string) {
  return new File(['test'], name, { type })
}

function expectsText(type: LoaderBlockType) {
  return type === 'single-text' || type.startsWith('one-image-one-text')
}

function imageCount(type: LoaderBlockType) {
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
  return type.startsWith('one-image-one-text') ? 1 : 0
}

describe('deleteLoaderTask', () => {
  it('sends a confirmed soft-delete request for a production task', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      projectId: '0888',
      taskNo: 2,
      deleted: true,
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await deleteLoaderTask({
      projectId: '0888',
      projectName: 'Design Atlas',
      taskNo: 2,
      taskName: 'Atrium Study',
      taskYear: 2026,
    }, 'secret', 'Atrium Study')

    expect(result).toEqual({ projectId: '0888', taskNo: 2, deleted: true })
    expect(fetchMock).toHaveBeenCalledWith('/api/loader/tasks/0888/2', {
      method: 'DELETE',
      headers: {
        Accept: 'application/json',
        'X-Loader-Password': 'secret',
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ confirmationName: 'Atrium Study' }),
    })
  })
})

describe('saveLoaderDraft', () => {
  it('preserves production media references when saving an edit draft', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      draftId: 20,
      status: 'active',
      intent: 'edit_task',
      title: 'Facade Review',
      payload: {},
      sourceProjectId: '0888',
      sourceTaskNo: 2,
      publishedProjectId: null,
      publishedTaskNo: null,
      createdAt: '2026-09-16T10:00:00Z',
      updatedAt: '2026-09-16T12:30:00Z',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    vi.stubGlobal('fetch', fetchMock)

    await saveLoaderDraft(baseState({
      thumbnail: null,
      draftThumbnail: undefined,
      productionThumbnail: { filename: 'thumbnail.webp', url: '/assets/0888_Design_Atlas/002_Facade_Review/thumbnail.webp' },
      blocks: [
        {
          id: 'source-block-0',
          type: 'one-image-one-text-right',
          texts: ['Existing text'],
          images: [media('Existing image', null, { filename: '00a.webp', url: '/assets/0888_Design_Atlas/002_Facade_Review/00a.webp' })],
          videos: [],
        },
        {
          id: 'source-block-1',
          type: 'single-video',
          texts: [],
          images: [],
          videos: [media('Existing video', null, { filename: '01a.mp4', url: '/assets/0888_Design_Atlas/002_Facade_Review/01a.mp4' })],
        },
      ],
    }), 'secret', 20, 'edit_task')

    const body = fetchMock.mock.calls[0]?.[1]?.body as FormData
    const payload = JSON.parse(String(body.get('payload')))
    expect(payload.enableRag).toBe(false)
    expect(payload.thumbnail.productionMedia).toEqual({ filename: 'thumbnail.webp', url: '/assets/0888_Design_Atlas/002_Facade_Review/thumbnail.webp' })
    expect(payload.blocks[0].images[0].productionMedia).toEqual({ filename: '00a.webp', url: '/assets/0888_Design_Atlas/002_Facade_Review/00a.webp' })
    expect(payload.blocks[1].videos[0].productionMedia).toEqual({ filename: '01a.mp4', url: '/assets/0888_Design_Atlas/002_Facade_Review/01a.mp4' })
  })
  it('sends replacement files instead of production media references when saving an edit draft', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      draftId: 21,
      status: 'active',
      intent: 'edit_task',
      title: 'Facade Review',
      payload: {},
      sourceProjectId: '0888',
      sourceTaskNo: 2,
      publishedProjectId: null,
      publishedTaskNo: null,
      createdAt: '2026-09-16T10:00:00Z',
      updatedAt: '2026-09-16T12:30:00Z',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    vi.stubGlobal('fetch', fetchMock)

    const replacementThumbnail = file('replacement-thumbnail.png', 'image/png')
    const replacementImage = file('replacement-image.png', 'image/png')

    await saveLoaderDraft(baseState({
      thumbnail: replacementThumbnail,
      draftThumbnail: undefined,
      productionThumbnail: { filename: 'thumbnail.webp', url: '/assets/0888_Design_Atlas/002_Facade_Review/thumbnail.webp?v=1' },
      blocks: [
        {
          id: 'source-block-0',
          type: 'one-image-one-text-right',
          texts: ['Existing text'],
          images: [media('Replacement image', replacementImage, { filename: '00a.webp', url: '/assets/0888_Design_Atlas/002_Facade_Review/00a.webp?v=1' })],
          videos: [],
        },
      ],
    }), 'secret', 21, 'edit_task')

    const body = fetchMock.mock.calls[0]?.[1]?.body as FormData
    const payload = JSON.parse(String(body.get('payload')))

    expect(body.get('draft-thumbnail')).toBe(replacementThumbnail)
    expect(body.get('draft-media-0')).toBe(replacementImage)
    expect(payload.thumbnail).toEqual({ draftMediaField: 'draft-thumbnail' })
    expect(payload.blocks[0].images[0]).toEqual({
      id: 'Replacement image',
      caption: 'Replacement image',
      draftMediaField: 'draft-media-0',
    })
  })
})
