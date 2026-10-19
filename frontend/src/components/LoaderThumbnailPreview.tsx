import { useEffect, useState } from 'react'
import type { LoaderDraftMedia, LoaderProductionMedia } from '../types/loader'
import { ThumbnailMedia } from './ThumbnailMedia'

export function LoaderThumbnailPreview({ draft, production, password }: {
  draft?: LoaderDraftMedia
  production?: LoaderProductionMedia
  password: string
}) {
  const [media, setMedia] = useState<{ poster: string; video?: string; still?: string } | null>(null)
  const [error, setError] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    const urls: string[] = []
    setMedia(null)
    setError(false)
    if (!draft) {
      if (production) setMedia({
        poster: production.filename.endsWith(".gif") ? production.url : production.posterUrl || production.url,
        still: production.filename.endsWith(".gif") ? production.posterUrl || undefined : undefined,
        video: production.filename.endsWith('.mp4') ? production.url : undefined,
      })
      return
    }
    const load = async (url: string) => {
      const response = await fetch(url, { headers: { 'X-Loader-Password': password }, signal: controller.signal })
      if (!response.ok) throw new Error('Thumbnail preview unavailable')
      const blob = await response.blob()
      if (controller.signal.aborted) throw new DOMException('Aborted', 'AbortError')
      const objectUrl = URL.createObjectURL(blob)
      urls.push(objectUrl)
      return objectUrl
    }
    void (async () => {
      const poster = await load(draft.posterUrl || draft.url)
      if (!controller.signal.aborted) setMedia({ poster })
      if (draft.contentType === 'image/gif') {
        const gif = await load(draft.url)
        if (!controller.signal.aborted) setMedia({ poster: gif, still: poster })
      }
      if (draft.contentType === 'video/mp4') {
        const video = await load(draft.url)
        if (!controller.signal.aborted) setMedia({ poster, video })
      }
    })().catch(() => { if (!controller.signal.aborted) setError(true) })
    return () => {
      controller.abort()
      urls.forEach((url) => URL.revokeObjectURL(url))
    }
  }, [draft, production, password])
  return <>
    {media ? <div className="thumbnail-preview" aria-label="Task thumbnail preview">
      <ThumbnailMedia key={`${media.poster}-${media.video}`} poster={media.poster} video={media.video} still={media.still} alt="Task thumbnail" />
    </div> : null}
    {error ? <p>Thumbnail preview unavailable. Try reopening the draft.</p> : null}
  </>
}
