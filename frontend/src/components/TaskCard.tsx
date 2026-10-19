import { ThumbnailMedia } from './ThumbnailMedia'
import { useState } from 'react'
import { handleInternalNavigation } from '../navigation'
import type { TaskCard as TaskCardData } from '../types/task'

interface TaskCardProps {
  task: TaskCardData
  resultLabel?: string
}

export function TaskCard({ task, resultLabel }: TaskCardProps) {
  const [imageFailed, setImageFailed] = useState(false)
  const hasThumbnail = Boolean(task.thumbnailUrl && !imageFailed)
  const detailHref = `/tasks/${encodeURIComponent(task.projectId)}/${task.taskNo}`
  const titleId = `task-${task.projectId}-${task.taskNo}`
  const canOpenLocalContent = Boolean(task.hasLocalContent)
  const canOpenExternalLink = Boolean(!task.hasLocalContent && task.link)

  const content = (
    <article
      className={`task-card${!canOpenLocalContent && !canOpenExternalLink ? ' task-card--unavailable' : ''}`}
      aria-labelledby={titleId}
    >
      <div className="task-card__media">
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
          <div className="task-card__media-fallback" aria-hidden="true" />
        )}
      </div>
      <div className="task-card__body">
        {resultLabel ? <p className="rag-source-label">{resultLabel}</p> : null}
        <h2 id={titleId} className="task-card__title">
          {task.name}
        </h2>
        {!canOpenLocalContent && !canOpenExternalLink ? (
          <p className="task-card__status">Content unavailable</p>
        ) : null}
      </div>
    </article>
  )

  if (canOpenLocalContent) {
    return (
      <a className="task-card-link" href={detailHref} onClick={handleInternalNavigation(detailHref)}>
        {content}
      </a>
    )
  }

  if (canOpenExternalLink && task.link) {
    return (
      <a className="task-card-link" href={task.link} rel="noreferrer" target="_blank">
        {content}
      </a>
    )
  }

  return (
    <div aria-disabled="true" className="task-card-link task-card-link--disabled">
      {content}
    </div>
  )
}
