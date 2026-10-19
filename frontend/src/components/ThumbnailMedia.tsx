import { useEffect, useRef } from 'react'
import './ThumbnailMedia.css'

interface ThumbnailMediaProps {
  poster: string
  video?: string | null
  still?: string | null
  alt: string
  onError?: () => void
}

/** The video URL is deliberately absent from the DOM until the card is visible. */
export function ThumbnailMedia({ poster, video, still, alt, onError }: ThumbnailMediaProps) {
  const gifImage = useRef<HTMLImageElement>(null)
  useEffect(() => {
    const image = gifImage.current
    if (!image || !still || !window.matchMedia || !window.IntersectionObserver) return
    const motion = window.matchMedia('(prefers-reduced-motion: reduce)')
    let visible = false
    const sync = () => { image.src = visible && !motion.matches && !document.hidden ? poster : still }
    const observer = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; sync() })
    observer.observe(image)
    motion.addEventListener('change', sync)
    document.addEventListener('visibilitychange', sync)
    return () => {
      observer.disconnect()
      motion.removeEventListener('change', sync)
      document.removeEventListener('visibilitychange', sync)
    }
  }, [poster, still])
  const element = useRef<HTMLVideoElement>(null)
  useEffect(() => {
    const player = element.current
    if (!player || !video || !window.matchMedia || !window.IntersectionObserver) return
    const motion = window.matchMedia('(prefers-reduced-motion: reduce)')
    let visible = false
    let disposed = false
    let failed = false
    let playbackAttempt = 0
    const shouldPlay = () => visible && !document.hidden && !motion.matches && !disposed && !failed
    const showPoster = () => { player.style.opacity = '0' }
    const sync = () => {
      const attempt = ++playbackAttempt
      if (!shouldPlay()) {
        player.pause()
        // Detach offscreen sources to stop buffering as well as decoding.
        if (player.hasAttribute('src')) {
          player.removeAttribute('src')
          player.load()
        }
        showPoster()
        return
      }
      if (!player.hasAttribute('src')) player.src = video
      void player.play()?.then(() => {
        if (!shouldPlay()) player.pause()
      }).catch(() => {
        // A pause can reject an older play promise after a newer one starts.
        if (disposed || attempt !== playbackAttempt) return
        failed = true
        sync()
      })
    }
    const playing = () => { if (shouldPlay()) player.style.opacity = '1' }
    const error = () => { failed = true; sync() }
    const observer = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting
      sync()
    })
    observer.observe(player)
    player.addEventListener('playing', playing)
    player.addEventListener('error', error)
    document.addEventListener('visibilitychange', sync)
    motion.addEventListener('change', sync)
    return () => {
      disposed = true
      observer.disconnect()
      document.removeEventListener('visibilitychange', sync)
      motion.removeEventListener('change', sync)
      player.removeEventListener('playing', playing)
      player.removeEventListener('error', error)
      player.pause()
      player.removeAttribute('src')
      player.load()
    }
  }, [video])

  return (
    <span className="thumbnail-media">
      <img ref={gifImage} src={still || poster} alt={alt} loading="lazy" onError={onError} />
      {video ? <video ref={element} muted loop playsInline preload="none" aria-hidden="true" tabIndex={-1} /> : null}
    </span>
  )
}
