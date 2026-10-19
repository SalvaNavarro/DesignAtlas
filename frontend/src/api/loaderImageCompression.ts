import type { LoaderContentBlock, LoaderFormState, LoaderMediaItem } from '../types/loader'
import { serializeLoaderForm } from './loader'

export interface CompressionSummary {
  imagesConsidered: number
  imagesCompressed: number
  originalTotalBytes: number
  compressedTotalBytes: number
  skippedCount: number
  failedCount: number
}

export interface PreparedLoaderForm {
  compressionSummary: CompressionSummary
  formData: FormData
}

interface CompressionOptions {
  maxDimension: number
  minBytes: number
  outputType: string
  quality: number
}

interface DecodedImage {
  close?: () => void
  height: number
  source: CanvasImageSource
  width: number
}

type CompressionStatus = 'compressed' | 'failed' | 'skipped'

interface CompressionResult {
  file: File
  status: CompressionStatus
}

const DEFAULT_OPTIONS: CompressionOptions = {
  maxDimension: 2000,
  minBytes: 1024 * 1024,
  outputType: 'image/jpeg',
  quality: 0.85,
}

const EMPTY_SUMMARY: CompressionSummary = {
  imagesConsidered: 0,
  imagesCompressed: 0,
  originalTotalBytes: 0,
  compressedTotalBytes: 0,
  skippedCount: 0,
  failedCount: 0,
}

export async function prepareCompressedLoaderForm(state: LoaderFormState): Promise<PreparedLoaderForm> {
  const summary = { ...EMPTY_SUMMARY }
  let thumbnail = state.thumbnail

  if (thumbnail && isImageFile(thumbnail)) {
    const result = await compressAndRecord(thumbnail, summary)
    thumbnail = result.file
  }

  const blocks =
    state.contentType === 'upload_new'
      ? await Promise.all(state.blocks.map((block) => compressBlock(block, summary)))
      : state.blocks

  return {
    compressionSummary: summary,
    formData: serializeLoaderForm({ ...state, thumbnail, blocks }),
  }
}

export async function compressImageFile(
  file: File,
  options: CompressionOptions = DEFAULT_OPTIONS,
): Promise<CompressionResult> {
  if (file.type === 'image/gif' || /\.gif$/i.test(file.name) || file.size < options.minBytes) {
    return { file, status: 'skipped' }
  }

  let image: DecodedImage | null = null

  try {
    image = await decodeImage(file)
    const scale = Math.min(1, options.maxDimension / Math.max(image.width, image.height))

    const width = Math.max(1, Math.round(image.width * scale))
    const height = Math.max(1, Math.round(image.height * scale))
    const canvas = document.createElement('canvas')
    canvas.width = width
    canvas.height = height

    const context = canvas.getContext('2d')
    if (!context) {
      return { file, status: 'failed' }
    }

    context.fillStyle = '#ffffff'
    context.fillRect(0, 0, width, height)
    context.drawImage(image.source, 0, 0, width, height)

    const blob = await canvasToBlob(canvas, options.outputType, options.quality)
    if (!blob) {
      return { file, status: 'failed' }
    }

    const compressedFile = new File([blob], compressedFileName(file.name), {
      lastModified: file.lastModified,
      type: options.outputType,
    })

    if (compressedFile.size >= file.size) {
      return { file, status: 'skipped' }
    }

    return { file: compressedFile, status: 'compressed' }
  } catch {
    return { file, status: 'failed' }
  } finally {
    image?.close?.()
  }
}

function isImageFile(file: File) {
  return file.type.startsWith('image/') || /\.(gif|jpe?g|png|webp)$/i.test(file.name)
}

async function compressBlock(block: LoaderContentBlock, summary: CompressionSummary): Promise<LoaderContentBlock> {
  const images = await Promise.all(block.images.map((image) => compressMediaItem(image, summary)))
  return { ...block, images }
}

async function compressMediaItem(item: LoaderMediaItem, summary: CompressionSummary): Promise<LoaderMediaItem> {
  if (!item.file || !isImageFile(item.file)) {
    return item
  }

  const result = await compressAndRecord(item.file, summary)
  return { ...item, file: result.file }
}

async function compressAndRecord(file: File, summary: CompressionSummary) {
  summary.imagesConsidered += 1
  summary.originalTotalBytes += file.size

  const result = await compressImageFile(file)
  summary.compressedTotalBytes += result.file.size

  if (result.status === 'compressed') {
    summary.imagesCompressed += 1
  } else if (result.status === 'failed') {
    summary.failedCount += 1
  } else {
    summary.skippedCount += 1
  }

  return result
}

async function decodeImage(file: File): Promise<DecodedImage> {
  if (typeof createImageBitmap === 'function') {
    const bitmap = await createImageBitmap(file)
    return {
      close: () => bitmap.close(),
      height: bitmap.height,
      source: bitmap,
      width: bitmap.width,
    }
  }

  return decodeImageElement(file)
}

function decodeImageElement(file: File): Promise<DecodedImage> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file)
    const image = new Image()

    image.onload = () => {
      URL.revokeObjectURL(url)
      resolve({
        height: image.naturalHeight || image.height,
        source: image,
        width: image.naturalWidth || image.width,
      })
    }
    image.onerror = () => {
      URL.revokeObjectURL(url)
      reject(new Error('Could not decode image.'))
    }
    image.src = url
  })
}

function canvasToBlob(canvas: HTMLCanvasElement, type: string, quality: number) {
  return new Promise<Blob | null>((resolve) => {
    canvas.toBlob(resolve, type, quality)
  })
}

function compressedFileName(name: string) {
  return name.replace(/\.[^.]+$/, '') + '.jpg'
}
