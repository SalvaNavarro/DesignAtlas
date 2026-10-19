# Loader Migration Implementation

The loader is now implemented as a shared backend ingestion pipeline instead of a route-specific legacy flow.

Simple flow schema:

```text
Legacy multipart form or seed script
        |
        v
POST /api/preview or POST /api/tasks
        |
        v
backend/services/loader.py
  - parse legacy field names
  - normalize payload
  - validate payload
        |
        +----------------------+
        |                      |
        v                      v
Preview flow               Production flow
build_preview_payload      create_task_from_loader
        |                      |
        |                      |- create/reuse Project
        |                      |- create Task
        |                      |- create UserTask links
        |                      |- save thumbnail
        |                      |- create Blocks
        |                      |- save images/videos
        |                      |- create Text/Image/Video rows
        |                      |- commit or rollback
        v                      v
preview assets            DB rows + production assets
PREVIEW_ASSETS_ROOT       UPLOAD_FOLDER / ASSET_ROOT
        |                      |
        v                      v
/preview-assets/...       /assets/...
```

`backend/services/loader.py` is the main entry point. It parses the legacy multipart form contract, including project metadata, task metadata, selected people, thumbnail upload, and nested block fields such as text, image, and video items. The parser converts those flat form keys into one normalized payload, ordered by DOM block index, so both preview and production submission use the same internal structure.

Validation also lives in the loader service. Before any write happens, the payload is checked for required task fields, valid project/category/visibility/user references, allowed block types, thumbnail presence for production submissions, and missing media files when captions are present. Validation errors are returned as structured API responses instead of HTML.

Preview and production then split into two service paths:

- `build_preview_payload(...)` creates a unique preview id, stores preview media under `PREVIEW_ASSETS_ROOT/<preview_id>`, and returns block content with `/preview-assets/...` URLs.
- `create_task_from_loader(...)` creates or resolves the project, creates the task and user links, saves `thumbnail.webp`, persists ordered blocks and their child rows, stores images as WebP and videos as MP4 with deterministic filenames, and returns the created task as API JSON.

Production writes are transaction-oriented. Database rows are created through repository helpers with deferred commits, and the loader service performs the final commit only after all media saves succeed. If anything fails, the database session is rolled back and the created task folder is removed.

The HTTP surface is now API-based:

- `GET /api/loader/options` returns projects, categories, visibility values, and users.
- `POST /api/preview` runs the preview flow.
- `POST /api/tasks` runs the production ingestion flow.

Asset delivery is explicit rather than catch-all. Production files are served from `/assets/<path>`, preview files from `/preview-assets/<preview_id>/<path>`, and task content serialization builds frontend-ready URLs from the stored filenames.
