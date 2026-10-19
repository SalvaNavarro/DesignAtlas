import { ThumbnailMedia } from './ThumbnailMedia'
import { useState, type ReactNode } from 'react'
import { handleInternalNavigation } from '../navigation'
import type { TaskCard as TaskCardData } from '../types/task'

interface HomeWorkGridProps {
  children?: ReactNode
  controls?: ReactNode
  footer?: ReactNode
  tasks?: TaskCardData[]
}

export function HomeWorkGrid({ children, controls, footer, tasks = [] }: HomeWorkGridProps) {
  return (
    <section className="home-work-grid" aria-label="Home Work Grid">
      <article className="home-work-grid__work-card">
        <div className="home-work-grid__work-card-content">
          <h1 className="home-work-grid__headline" aria-label="Latest Work">
            <span className="home-work-grid__headline-word home-work-grid__headline-word--latest" aria-hidden="true">Latest</span>
            <span className="home-work-grid__headline-word home-work-grid__headline-word--work" aria-hidden="true">Work</span>
          </h1>
          {controls ? <div className="home-work-grid__controls">{controls}</div> : null}
        </div>
      </article>
      {children}
      {tasks.map((task, index) => (
        <HomeWorkTaskCard key={`${task.projectId}-${task.taskNo}-${index}`} instanceIndex={index} task={task} />
      ))}
      {footer}
    </section>
  )
}

interface HomeWorkTaskCardProps {
  instanceIndex: number
  task: TaskCardData
  newTab?: boolean
  resultLabel?: string
}

export function HomeWorkTaskCard({ instanceIndex, task, newTab = false, resultLabel }: HomeWorkTaskCardProps) {
  const [imageFailed, setImageFailed] = useState(false)
  const hasThumbnail = Boolean(task.thumbnailUrl && !imageFailed)
  const detailHref = `/tasks/${encodeURIComponent(task.projectId)}/${task.taskNo}`
  const titleId = `home-task-${task.projectId}-${task.taskNo}-${instanceIndex}`
  const canOpenLocalContent = Boolean(task.hasLocalContent)
  const canOpenExternalLink = Boolean(!task.hasLocalContent && task.link)
  const metadata = taskMetadata(task)

  const content = (
    <article
      className={`home-work-card${!canOpenLocalContent && !canOpenExternalLink ? ' home-work-card--unavailable' : ''}`}
      aria-labelledby={titleId}
    >
      <div className="home-work-card__media">
        {hasThumbnail ? (
          <ThumbnailMedia
            key={`${task.thumbnailUrl}-${task.thumbnailVideoUrl}`}
            poster={task.thumbnailUrl!}
            video={task.thumbnailVideoUrl}
            still={task.thumbnailPosterUrl}
            alt={`${task.name} thumbnail`}
            onError={() => setImageFailed(true)}
          />
        ) : (
          <div className="home-work-card__media-fallback" aria-hidden="true" />
        )}
      </div>
      <div className="home-work-card__scrim" aria-hidden="true" />
      {resultLabel ? <span className="home-work-card__source">{resultLabel}</span> : null}
      <div className="home-work-card__content">
        <h2 id={titleId} className="home-work-card__title">
          {task.name}
        </h2>
        {metadata ? <p className="home-work-card__meta">{metadata}</p> : null}
        {!canOpenLocalContent && !canOpenExternalLink ? (
          <p className="home-work-card__status">Content unavailable</p>
        ) : null}
      </div>
    </article>
  )

  if (canOpenLocalContent) {
    return (
      <a className="home-work-card-link" href={detailHref} onClick={newTab ? undefined : handleInternalNavigation(detailHref)} target={newTab ? '_blank' : undefined} rel={newTab ? 'noopener noreferrer' : undefined} aria-label={newTab ? task.name + ' (opens in a new tab)' : undefined}>
        {content}
      </a>
    )
  }

  if (canOpenExternalLink && task.link) {
    return (
      <a className="home-work-card-link" href={task.link} rel="noopener noreferrer" target="_blank" aria-label={newTab ? task.name + ' (opens in a new tab)' : undefined}>
        {content}
      </a>
    )
  }

  return (
    <div aria-disabled="true" aria-label={task.name} className="home-work-card-link home-work-card-link--disabled">
      {content}
    </div>
  )
}

function taskMetadata(task: TaskCardData) {
  return task.projectName
}
