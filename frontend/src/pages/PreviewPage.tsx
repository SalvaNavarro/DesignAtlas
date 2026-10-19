import { LOADER_PREVIEW_STORAGE_KEY } from '../api/loader'
import { ContentBlocksRenderer } from '../components/ContentBlocksRenderer'
import { Header } from '../components/Header'
import type { LoaderPreviewPayload } from '../types/loader'
import './TaskDetailPage.css'

export function PreviewPage() {
  const preview = readPreviewPayload()

  if (!preview) {
    return (
      <main className="task-detail-page">
        <Header />
        <section className="task-detail-page__state" aria-live="polite">
          <h1>Preview unavailable</h1>
          <p>Generate a preview from the loader to view it here.</p>
        </section>
      </main>
    )
  }

  return (
    <main className="task-detail-page">
      <Header
        meta={
          <dl>
            <div>
              <dt>Status</dt>
              <dd>Preview</dd>
            </div>
            <div>
              <dt>Preview ID</dt>
              <dd>{preview.previewId}</dd>
            </div>
          </dl>
        }
        title={preview.name}
        variant="detail"
      />

      <ContentBlocksRenderer blocks={preview.content} taskName={preview.name} />
    </main>
  )
}

function readPreviewPayload(): LoaderPreviewPayload | null {
  const raw = sessionStorage.getItem(LOADER_PREVIEW_STORAGE_KEY)

  if (!raw) {
    return null
  }

  try {
    return JSON.parse(raw) as LoaderPreviewPayload
  } catch {
    return null
  }
}
