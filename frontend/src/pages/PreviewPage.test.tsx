import { render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { LOADER_PREVIEW_STORAGE_KEY } from '../api/loader'
import type { LoaderPreviewPayload } from '../types/loader'
import { PreviewPage } from './PreviewPage'

afterEach(() => sessionStorage.clear())

it.each([null, '/thumbnail.mp4'])('renders task content without its thumbnail (video: %s)', thumbnailVideoUrl => {
  const preview: LoaderPreviewPayload = {
    previewId: 'preview-1',
    name: 'Hexagonal grid study',
    thumbnailUrl: '/thumbnail.webp',
    thumbnailVideoUrl,
    thumbnailPosterUrl: '/thumbnail-poster.webp',
    content: [
      { type: 'single-text', texts: ['Hexagonal grid introduction.'] },
      { type: 'single-image', imagesWithCaptions: [{ src: '/content.webp', caption: 'Study image' }] },
    ],
  }
  sessionStorage.setItem(LOADER_PREVIEW_STORAGE_KEY, JSON.stringify(preview))

  const { container } = render(<PreviewPage />)

  expect(screen.getByRole('heading', { name: preview.name })).toBeTruthy()
  expect(screen.getByText('Hexagonal grid introduction.')).toBeTruthy()
  expect(screen.getByRole('img', { name: 'Study image' }).getAttribute('src')).toBe('/content.webp')
  expect(screen.queryByRole('img', { name: `${preview.name} thumbnail` })).toBeNull()
  expect(container.querySelector('video')).toBeNull()
})
