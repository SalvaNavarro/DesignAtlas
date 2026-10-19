# Design Atlas Legacy Migration Plan

This migration should treat the old Flask/Jinja application as the source of business behavior, data shape, and media handling rules, but not as the target architecture. The new stack should split responsibilities clearly:

- Flask remains the backend runtime, database owner, media processor, and API provider.
- React/Vite becomes the page and interaction layer.
- SQLite and uploaded assets stay outside timestamped code releases in the shared server folders.
- Deployment builds the frontend locally, deploys a complete release, creates a per-release `.venv`, and points IIS at the stable `current` junction.

The main goal is equivalent behavior with a cleaner boundary between backend data endpoints and frontend screens.

## Architectural Translation

### Legacy Flask/Jinja To New Flask/React

The legacy app renders pages directly with Flask templates. In the new stack, those page routes should mostly become React routes backed by JSON endpoints.

Legacy page routes:

```text
GET /
GET /projects
GET /<project_id>/<task_no>
GET /loader
GET /db_management
```

New frontend routes:

```text
/
/projects
/projects/:projectId/:taskNo
/loader
/db-management
```

New backend API endpoints:

```text
GET    /api/health
GET    /api/home
GET    /api/tasks
GET    /api/tasks/<project_id>/<task_no>
GET    /api/loader/options
POST   /api/preview
POST   /api/tasks
DELETE /api/tasks/<project_id>/<task_no>
```

The root Flask route should continue to serve `frontend/dist/index.html` in production. React should own the user-facing page navigation. Flask should own `/api/...` and uploaded media routes.

### What Should Stay In Flask

Keep these responsibilities in the backend:

- SQLAlchemy models and database transactions.
- Task/project/user/category/visibility CRUD.
- Composite primary key behavior.
- `next_task_no(project_id)`.
- Uploaded media validation.
- Image conversion to WebP with Pillow.
- Video conversion to MP4 with ffmpeg.
- Asset path generation.
- Preview file staging.
- Seed/reset tooling, with production-safe safeguards.
- Shared path configuration through environment variables.

These are server-side concerns and should not move to React.

### What Should Move To React

Move these responsibilities to the frontend:

- Home page layout.
- Projects grid.
- Project/task detail page rendering.
- Loader/editor form UI.
- Block add/remove/reorder behavior.
- Preview screen.
- DB management UI.
- Hover interactions and scroll animations.
- Capabilities graph.
- Word limit feedback and client-side validation.

React should call Flask endpoints to read/write data. The frontend should not know database details beyond the API response contracts.

## Suggested New Backend Structure

Use small modules with explicit responsibilities:

```text
backend/
  __init__.py
  config.py
  extensions.py
  models.py
  api.py
  frontend.py
  repositories.py
  services/
    media.py
    content_blocks.py
    previews.py
    seeds.py
```

Recommended responsibilities:

- `backend/__init__.py`: `create_app()`, config loading, extension initialization, blueprint registration.
- `backend/frontend.py`: React `index.html` serving and frontend fallback routes.
- `backend/api.py`: API blueprints while the API is still small.
- `backend/models.py`: SQLAlchemy schema.
- `backend/repositories.py`: database read/write helpers.
- `backend/services/media.py`: image/video save and conversion.
- `backend/services/content_blocks.py`: content block parsing/serialization.
- `backend/services/previews.py`: preview folder creation and preview content generation.
- `backend/services/seeds.py`: seed/reset routines with explicit dev-only protection.

If `api.py` becomes large, split it later:

```text
backend/routes/
  health.py
  home.py
  tasks.py
  loader.py
  preview.py
  admin.py
```

## Suggested Frontend Structure

Keep frontend feature code grouped around user workflows:

```text
frontend/src/
  api/
    client.ts
    tasks.ts
    loader.ts
  components/
    Layout.tsx
    ProjectGrid.tsx
    ContentBlock.tsx
    TeamGrid.tsx
  pages/
    HomePage.tsx
    ProjectsPage.tsx
    TaskPage.tsx
    LoaderPage.tsx
    PreviewPage.tsx
    DbManagementPage.tsx
  types/
    api.ts
  utils/
    blockForm.ts
    assetUrls.ts
```

The frontend should receive normalized JSON from Flask and render it with React components rather than reproducing Jinja template logic.

## Data Model Migration

The existing schema maps well into the new app. Preserve these tables and relationships first:

- `Category`
- `Visibility`
- `Project`
- `Task`
- `User`
- `UserTask`
- `Block`
- `Text`
- `Image`
- `Video`

Preserve these behaviors intentionally:

- `Task` uses composite primary key `(project_id, task_no)`.
- `task_no` starts at `0` per project.
- Task URLs include both project id and task number.
- Block ordering is stored by `block_no`.
- Text/image/video numbering is local to each block.
- Link-only tasks redirect/open their external `Task.link` when no content blocks exist.

For the new stack, add serializer functions that convert ORM rows into API-safe JSON. The most important shape to preserve is the content block structure:

```json
{
  "type": "single-image",
  "images": ["0888_Design_Atlas/000_Task/00a.webp"],
  "captions": ["Caption"],
  "imagesWithCaptions": [
    {
      "src": "0888_Design_Atlas/000_Task/00a.webp",
      "caption": "Caption"
    }
  ],
  "texts": [],
  "videosWithCaptions": []
}
```

Use camelCase in frontend API responses if preferred, but keep conversion centralized so the database naming remains stable.

## API Contracts To Build First

Start with read-only endpoints before migrating the loader.

### `GET /api/health`

Returns:

```json
{ "status": "ok" }
```

### `GET /api/home`

Returns:

```json
{
  "featuredTasks": [],
  "categories": [],
  "team": []
}
```

This replaces `create_home()`.

### `GET /api/tasks`

Returns all task cards for the projects grid.

Each item should include:

- `projectId`
- `taskNo`
- `taskYear`
- `name`
- `categoryId`
- `categoryName`
- `thumbnailUrl`
- `link`
- `hasLocalContent`

### `GET /api/tasks/<project_id>/<task_no>`

Returns one task page payload:

- task metadata
- project metadata
- category
- visibility
- team members
- content blocks
- external link behavior flag

If the task has no local blocks and has an external link, return JSON that tells React to show/open that link rather than silently redirecting from the API.

### `GET /api/loader/options`

Returns loader dropdown/options data:

- projects
- categories
- visibility values
- users

### `POST /api/preview`

Accepts the loader multipart form contract initially. Returns a preview payload instead of rendering `preview.html`.

### `POST /api/tasks`

Accepts the loader multipart form contract and writes project/task/content/media data.

### `DELETE /api/tasks/<project_id>/<task_no>`

Replace the legacy delete-by-task-name behavior with composite-key deletion. Deleting by name is risky because task names may not be unique.

## Media And Asset Handling

The legacy app has important media behavior that should be preserved:

- Production images convert to WebP.
- Production videos transcode to MP4.
- Thumbnails are named `thumbnail.webp`.
- Content image/video filenames use block number plus letter.
- Preview files are isolated under a unique preview id.
- Uploaded production assets are stored outside the release folder.

In the new deployment architecture, production paths should use:

```text
C:\inetpub\sites\<target>\shared\assets
C:\inetpub\sites\<target>\shared\preview
C:\inetpub\sites\<target>\shared\data
C:\inetpub\sites\<target>\shared\logs
```

The backend should expose asset URLs through API responses. React should not build disk paths. It should receive URLs such as:

```text
/assets/0888_Design_Atlas/000_Component_Based_Shelters/thumbnail.webp
/preview/<preview_id>/<filename>
```

The Flask asset route should be narrower than the legacy catch-all route if possible:

```text
GET /assets/<path:filename>
GET /preview-assets/<preview_id>/<path:filename>
```

This avoids conflicts with React client-side routes.

## Loader Migration

The loader is the most complex part and should migrate after read-only pages are working.

Recommended approach:

1. Preserve the existing multipart field naming contract at first.
2. Rebuild the form UI in React.
3. Keep the backend parser compatible with the old field names.
4. Once behavior is equivalent, optionally replace the nested form field names with a cleaner JSON metadata payload plus file uploads.

Initial React form can still submit fields like:

```text
blocks[0][blockID]
blocks[0][blockType]
blocks[0][texts][0][content]
blocks[0][images][0][file]
blocks[0][images][0][caption]
```

That lowers migration risk because the backend parser can be ported directly.

Later, a cleaner API could submit:

```text
metadata: JSON string
files: multipart file fields keyed by generated ids
```

Do that only after the old behavior is fully covered.

## Frontend Page Migration

Translate Jinja templates into React components:

- `home.html` -> `HomePage.tsx`
- `projects.html` -> `ProjectsPage.tsx`
- `project.html` -> `TaskPage.tsx`
- `preview.html` -> `PreviewPage.tsx`
- `loader.html` -> `LoaderPage.tsx`
- block partials -> `ContentBlock` component variants
- `project_thumbs.html` -> `ProjectGrid`
- `team_thumbs.html` -> `TeamGrid`

For the block templates, use a discriminated union in TypeScript:

```ts
type ContentBlock =
  | { type: "single-text"; texts: string[] }
  | { type: "single-image"; imagesWithCaptions: ImageCaption[] }
  | { type: "single-video"; videosWithCaptions: VideoCaption[] }
  | { type: string; [key: string]: unknown };
```

This makes unsupported block types visible during development.

## Animation And Legacy JavaScript

Do not migrate old browser scripts directly as global files. Recreate behavior as React components/hooks:

- p5 capabilities graph can become a dedicated `CapabilitiesGraph` component.
- GSAP ScrollTrigger can be wrapped in a `useEffect` hook per page/component.
- Hover behavior on project thumbnails should become component state/CSS rather than injected global style blocks.
- RAG scripts should not be included until matching routes/UI exist.

Legacy JavaScript that assumes specific DOM ids should either be deleted or rewritten defensively.

## CI/CD And Deployment Considerations

The deployment pipeline should stay aligned with the current scripts:

1. Build frontend locally with Vite.
2. Verify `frontend/dist/index.html` exists.
3. Stage only manifest-listed files/folders.
4. Exclude `node_modules`, `.venv`, caches, debug logs, and local runtime files.
5. Copy release to remote staging.
6. Create a timestamped server release.
7. Create a per-release `.venv`.
8. Point `current` at the new release.
9. Configure IIS/FastCGI using stable `current` paths.
10. Keep shared DB/assets/previews/logs outside release folders.

The server should not need Node/npm for production deployment. Node stays on the developer/build machine.

## Risks And Decisions

Important choices to make deliberately:

- Use migrations before production content matters. `db.create_all()` is fine only for early development.
- Preserve composite primary keys unless there is a strong reason to change the database identity model.
- Replace delete-by-task-name with delete-by-composite-key.
- Fix video MIME type to `video/mp4`.
- Fix portrait block caption rendering.
- Make seed/reset commands development-only unless explicitly approved.
- Avoid a broad catch-all asset route that competes with React routes.
- Decide whether preview media needs cleanup/expiry.

## Step-By-Step Plan

1. Stabilize the backend package structure.
   Move `create_app()` into `backend/__init__.py` or keep `backend/app_factory.py`, but choose one pattern and make `app.py` only import and expose `app = create_app()`.

2. Finalize backend configuration.
   Use environment variables for production paths and a local `instance/` fallback for development. Add `instance/` to `.gitignore`.

3. Port and validate the database models.
   Keep the legacy schema and composite keys. Start with the current `backend/models.py`, then compare it against the legacy model list field by field.

4. Add a repository layer.
   Port CRUD helpers, `next_task_no()`, block-child selectors, commit/rollback handling, and task/content query helpers into `backend/repositories.py`.

5. Add read-only API endpoints.
   Implement `/api/health`, `/api/home`, `/api/tasks`, and `/api/tasks/<project_id>/<task_no>` before touching loader submission.

6. Build frontend read-only pages.
   Recreate home, projects grid, and task detail pages in React using the new read-only APIs.

7. Port asset serving.
   Implement explicit asset routes such as `/assets/<path>` and `/preview-assets/<path>`. Update API responses so React receives URLs, not filesystem paths.

8. Port content block rendering.
   Convert each Jinja block partial into a React component variant. Preserve layout behavior first, then refine styling.

9. Port media services.
   Move WebP image conversion, MP4 video conversion, thumbnail saving, and generated filename/path logic into backend service modules.

10. Port preview generation.
    Implement `POST /api/preview` with the old form field parsing contract and return preview JSON for React to render.

11. Port loader submission.
    Implement `POST /api/tasks` to create projects, tasks, user-task rows, blocks, texts, images, and videos.

12. Rebuild the loader UI in React.
    Preserve block type choices, block reordering, word limits, project selection behavior, people selector behavior, preview, and submit flow.

13. Port DB management carefully.
    Replace delete-by-task-name with delete-by-identity. Add confirmation and return structured success/error responses.

14. Add seed commands.
    Port categories, visibility, users, and base project seeding. Make destructive reset behavior development-only by default.

15. Add migrations before real content.
    Introduce Flask-Migrate/Alembic once models stabilize. For deployment, run migrations against the shared SQLite database with backups.

16. Verify local development.
    Use `make be`, `make fe`, and `make run`. Confirm React can call Flask APIs and that uploaded/preview assets resolve locally.

17. Verify deployment.
    Run `make deploy`, then `make server-debug`. Confirm IIS points to `current`, FastCGI uses `current\.venv`, and React assets load from `frontend/dist`.

18. Verify rollback.
    Deploy two versions, roll back, and confirm the debugger reports matching `current` paths for `web.config`, handler mapping, and FastCGI arguments.

19. Clean legacy artifacts.
    Remove unused RAG scripts/routes, old Jinja-only assumptions, unsafe reset behavior, and broad catch-all routes once equivalent React/API behavior exists.

20. Document the API contracts.
    Add request/response examples for each endpoint before frontend work grows, so React and Flask stay aligned.
