import { useEffect, useRef, useState } from 'react'
import type { BlockImage, BlockVideo, ContentBlock, TaskDetail } from '../types/task'
import './ContentBlocksRenderer.css'

interface ContentBlocksRendererProps {
  blocks: ContentBlock[]
  taskName: string
}

interface BlockProps {
  block: ContentBlock
  taskName: string
}

export function ContentBlocksRenderer({ blocks, taskName }: ContentBlocksRendererProps) {
  if (blocks.length === 0) {
    return (
      <section className="content-blocks__empty">
        <p>No local content blocks are available for this task.</p>
      </section>
    )
  }

  return (
    <article className="content-blocks" aria-label={`${taskName} content`}>
      {blocks.map((block, index) => (
        <RenderedBlock
          block={block}
          key={`${block.blockNo ?? index}-${block.type}`}
          taskName={taskName}
        />
      ))}
    </article>
  )
}

function RenderedBlock(props: BlockProps) {
  switch (props.block.type) {
    case 'single-text':
      return <SingleTextBlock {...props} />
    case 'single-image':
      return <ImageGridBlock columns="single" {...props} />
    case 'two-images':
      return <ImageGridBlock columns="two" {...props} />
    case 'three-images':
      return <ImageGridBlock columns="three" {...props} />
    case 'four-images':
      return <ImageGridBlock columns="four" {...props} />
    case 'one-image-one-text-left':
      return <ImageTextBlock imageSide="right" split="wide-media" {...props} />
    case 'one-image-one-text-right':
      return <ImageTextBlock imageSide="left" split="wide-media" {...props} />
    case 'one-image-one-text-portrait-left':
      return <ImageTextBlock imageSide="left" split="even" variant="portrait" {...props} />
    case 'one-image-one-text-portrait-right':
      return <ImageTextBlock imageSide="right" split="even" variant="portrait" {...props} />
    case 'single-video':
      return <SingleVideoBlock {...props} />
    default:
      return <FallbackBlock {...props} />
  }
}

function BlockWrapper({
  children,
  className = '',
}: {
  children: React.ReactNode
  className?: string
}) {
  const ref = useRef<HTMLElement | null>(null)
  const [visible, setVisible] = useState(false)

  useEffect(() => {
    const node = ref.current

    if (!node) {
      return undefined
    }

    if (!('IntersectionObserver' in window)) {
      setVisible(true)
      return undefined
    }

    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry?.isIntersecting) {
          setVisible(true)
          observer.disconnect()
        }
      },
      { rootMargin: '0px 0px -12% 0px', threshold: 0.12 },
    )

    observer.observe(node)
    return () => observer.disconnect()
  }, [])

  return (
    <section
      className={`reveal-block content-block ${className}`}
      data-visible={visible ? 'true' : 'false'}
      ref={ref}
    >
      {children}
    </section>
  )
}

function SingleTextBlock({ block }: BlockProps) {
  return (
    <BlockWrapper className="content-block--text">
      <TextContent texts={block.texts ?? []} anchors={block.textAnchors} />
    </BlockWrapper>
  )
}

function ImageGridBlock({
  block,
  columns,
  taskName,
}: BlockProps & { columns: 'single' | 'two' | 'three' | 'four' }) {
  const images = getImages(block)

  return (
    <BlockWrapper className={`content-block--images content-block--images-${columns}`}>
      {images.map((image, index) => (
        <ImageTile image={image} key={`${image.src}-${index}`} taskName={taskName} />
      ))}
    </BlockWrapper>
  )
}

function ImageTextBlock({
  block,
  imageSide,
  split,
  taskName,
  variant = 'landscape',
}: BlockProps & {
  imageSide: 'left' | 'right'
  split: 'wide-media' | 'even'
  variant?: 'landscape' | 'portrait'
}) {
  const image = getImages(block)[0]
  const imageColumn = image ? <ImageTile image={image} taskName={taskName} variant={variant} /> : null
  const textColumn = <TextContent texts={block.texts ?? []} anchors={block.textAnchors} />

  return (
    <BlockWrapper
      className={`content-block--image-text content-block--image-${imageSide} content-block--split-${split} content-block--${variant}`}
    >
      {imageSide === 'left' ? imageColumn : textColumn}
      {imageSide === 'left' ? textColumn : imageColumn}
    </BlockWrapper>
  )
}

function SingleVideoBlock({ block, taskName }: BlockProps) {
  const videos = block.videosWithCaptions ?? []

  return (
    <BlockWrapper className="content-block--videos">
      {videos.map((video, index) => (
        <VideoTile key={`${video.src}-${index}`} taskName={taskName} video={video} />
      ))}
    </BlockWrapper>
  )
}

function FallbackBlock({ block, taskName }: BlockProps) {
  return (
    <BlockWrapper className="content-block--fallback">
      <TextContent texts={block.texts ?? []} anchors={block.textAnchors} />
      {getImages(block).map((image, index) => (
        <ImageTile image={image} key={`${image.src}-${index}`} taskName={taskName} />
      ))}
      {(block.videosWithCaptions ?? []).map((video, index) => (
        <VideoTile key={`${video.src}-${index}`} taskName={taskName} video={video} />
      ))}
    </BlockWrapper>
  )
}

function ImageTile({
  image,
  taskName,
  variant = 'landscape',
}: {
  image: BlockImage
  taskName: string
  variant?: 'landscape' | 'portrait'
}) {
  const caption = image.caption?.trim()
  const alt = caption || `${taskName} image`

  return (
    <figure className={`block-media block-media--${variant}`}>
      <div className="block-media__frame">
        <img alt={alt} loading="lazy" src={image.src} />
      </div>
      {caption ? <figcaption id={image.sourceAnchor}>{caption}</figcaption> : null}
    </figure>
  )
}

function VideoTile({ video, taskName }: { video: BlockVideo; taskName: string }) {
  const caption = video.caption?.trim()

  return (
    <figure className="block-media block-media--video">
      <div className="block-media__frame">
        <video aria-label={caption || `${taskName} video`} controls preload="metadata" src={video.src} />
      </div>
      {caption ? <figcaption id={video.sourceAnchor}>{caption}</figcaption> : null}
    </figure>
  )
}

function TextContent({ texts, anchors }: { texts: string[]; anchors?: string[] }) {
  if (texts.length === 0) {
    return null
  }

  return (
    <div className="block-text">
      {texts.map((text, index) => (
        <p key={index} id={anchors?.[index]}>{text}</p>
      ))}
    </div>
  )
}

function getImages(block: ContentBlock): BlockImage[] {
  if (block.imagesWithCaptions && block.imagesWithCaptions.length > 0) {
    return block.imagesWithCaptions
  }

  return (block.images ?? []).map((src, index) => ({
    src,
    caption: block.captions?.[index] ?? null,
  }))
}

export type { TaskDetail }
