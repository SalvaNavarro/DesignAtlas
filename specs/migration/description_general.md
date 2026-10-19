# Design Atlas Application Description

This document describes how the current `./app` folder works so the application can be recreated in another repository with equivalent behavior and adjusted later.

## Purpose

The application is a Flask web application for the Design Atlas. It displays a portfolio-style knowledge base of architectural projects, team members, and capability categories. The core content unit is a **task** belonging to a **project**. Each task can either render a locally stored page made from ordered content blocks, or redirect to an external link if no local content blocks exist.

The app also includes an internal content loader where an editor can create a new project or select an existing project, add a new task, attach team members, upload a thumbnail, build content blocks with text/images/videos, preview the generated page, and submit the task into the database.

## Frameworks And Runtime

The app uses:

- Flask for routing and Jinja template rendering.
- Flask-SQLAlchemy for ORM/database access.
- SQLite as the configured database backend.
- Tailwind CSS for styling, compiled from `app/static/src/input.css` into `app/static/dist/output.css`.
- Vanilla JavaScript for loader form behavior, project grid hover behavior, and legacy RAG chat behavior.
- p5.js on the home page for the capabilities circle graph.
- GSAP and ScrollTrigger on standard pages for reveal-on-scroll animations.
- Pillow for uploaded image conversion to WebP.
- ffmpeg, called through `subprocess`, for uploaded video conversion to browser-friendly MP4.

The Flask app factory is in `app/__init__.py`. `create_app(mode=None)` reads `APP_MODE` from the environment and defaults to `"production"`. In development mode it loads `DevelopmentConfig`; otherwise it loads `ProductionConfig`. The app creates a `Flask` object with `instance_path` set to the shared instance folder, initializes the global SQLAlchemy extension from `app/extensions.py`, and registers the `main` blueprint from `app/routes/main.py`.

Local development is run through `app/__main__.py`, which calls `create_app("development")` and serves on `127.0.0.1:5000` with debug enabled. The root-level `run.py` is a generic module runner that defaults to running the `app` module.

## Configuration And Storage Paths

Important paths are defined in `config.py`.

In development:

- Database: `instance/development.db`
- Uploaded production assets: `app/static/assets`
- Preview assets: `app/static/preview`

In production:

- Database: `<site root>/shared/instance/production.db`
- Uploaded production assets: `<site root>/shared/assets`
- Preview assets: `<site root>/shared/preview`

The production app ensures the shared instance and shared asset directories exist. This means code releases can be replaced while uploaded content and the database persist outside the release folder.

The logical asset paths used in templates are always relative to the configured upload or preview folder. The app has a catch-all asset route that serves files from these folders.

## Flask Routes

All routes are registered on the `main` blueprint in `app/routes/main.py`.

### `GET /`

Renders the home page through `create_home()`.

The home page shows:

- A full viewport fixed video hero using `static/home/hero.mp4`.
- A fixed Design Atlas logo using `static/home/logo.svg`.
- A "Featured work" grid showing the first nine tasks from the database.
- A "See all" link to `/projects`.
- A capabilities graph rendered by `app/static/js/capabilities.js`.
- A mission statement.
- A team grid built from seeded `User` rows.

### `GET /projects`

Renders all tasks as a project/work grid through `create_all_projects_page()`. It uses the same thumbnail partial as the home page but includes every task in the database.

### `GET /<project_id>/<task_no>`

Endpoint name: `main.project_generic`.

This route renders a single task page. It receives a string `project_id` and an integer `task_no`, constructs the composite task id `(project_id, task_no)`, and calls `create_project_ui(task_id)`.

If the task has local content blocks, it renders `templates/project.html` with:

- `task_metadata`
- `content`

If no local content blocks are found, it redirects to `task_metadata["t_link"]`. This allows a task to behave as a link-only project entry.

### Catch-All Asset Route

Route: `GET /<path:filename>`.

This route serves uploaded assets outside Flask's normal `static` folder handling.

If the requested filename starts with `preview/`, it serves from the configured `PREVIEW_FOLDER`. Otherwise, it serves from the configured `UPLOAD_FOLDER`.

It uses `safe_join()` and `send_from_directory()` to prevent path traversal and return files safely. This route is why templates can call `url_for("main.uploaded_assets", filename=image)` where `image` is a relative asset path such as `0888_Design_Atlas/000_Task_Name/thumbnail.webp` or `preview/<uuid>/<filename>`.

### `GET /loader`

Renders the content loader form through `create_loader()`.

The loader page receives:

- Existing projects, sorted by `project_id`.
- Categories from the `Category` table.
- Visibility choices from the `Visibility` table.
- Users from the `User` table, with the first user skipped by `users = users[1:]`.

### `POST /preview`

Builds a temporary preview from the loader form without writing database rows.

The route calls `build_preview(request)` from `app/loader/loader_web.py`. That function:

- Creates a unique preview id with `uuid4().hex`.
- Creates a preview folder under the configured preview root.
- Parses block types, text fields, image captions, video captions, and uploaded files using the same form field naming convention as the production submit path.
- Saves uploaded preview files directly using their secure original filenames.
- Returns a `content` list shaped like the production task page content.

The route renders `templates/preview.html`, passing:

- `content`
- `name`, taken from `name` if present, otherwise from `task_name`
- `summary`, currently read from the form if present
- `preview_id`

### `POST /loaded`

Submits the loader form and writes the task to the database and asset storage.

The route:

1. Reads `project_select`.
2. If `project_select == "new"`, reads project metadata and creates a `Project`.
3. Otherwise uses the selected existing project id.
4. Reads task metadata: task name, task year, visibility id, category id, external link.
5. Reads selected team member ids from repeated `person_ids` hidden fields.
6. Creates a `Task`. The task number is assigned by `next_task_no(project_id)`, starting at `0` for the first task in a project.
7. Creates the task asset folder via `generate_path(task)`.
8. Creates `UserTask` join rows for the selected users.
9. Saves the uploaded thumbnail as `thumbnail.webp`.
10. Parses content block metadata, text fields, image/video files, and captions from the submitted multipart form.
11. Creates `Block` rows in DOM order.
12. Calls `process_content_blocks()` to save each uploaded image/video and create matching `Text`, `Image`, and `Video` rows.
13. Renders `loaded.html`.

### `GET /db_management`

Renders a simple management form listing tasks by project id and task name.

### `POST /db_success`

Deletes all tasks matching the submitted task name. It finds tasks where `task.name == request.form["task_select"]`, then deletes each by composite primary key `(project_id, task_no)`.

### Legacy RAG Routes

There is commented-out RAG functionality for `/rag` and `/rag/projects`. The JavaScript files `functions.js` and `main.js` still assume these elements/routes exist, but the routes are currently disabled. This means the scripts are legacy/shared artifacts and should either be kept only where the matching DOM exists or made defensive in a future cleanup.

## Database Schema

Models are defined in `app/database/models.py`.

### `Category`

Table: `category`

- `category_id`: integer primary key, autoincrement.
- `name`: unique non-null string.
- Relationship: `tasks`.

Seed values come from `app/database/capabilities.json`.

### `Visibility`

Table: `visibility`

- `visibility_id`: integer primary key, autoincrement.
- `name`: unique non-null string.
- Relationship: `tasks`.

Seed values come from `app/database/visibility.json`. Current values are `Public` and `Internal`.

### `Project`

Table: `project`

- `project_id`: string primary key. This supports codes like `P15777` and `0888`.
- `confidential`: boolean, defaults to false.
- `name`: non-null string.
- `year`: non-null integer.
- `client`: nullable string.
- `collaborators`: nullable string.
- Relationship: `tasks`, cascading delete-orphan.

### `Task`

Table: `task`

Composite primary key:

- `project_id`
- `task_no`

Fields:

- `project_id`: foreign key to `project.project_id`.
- `category_id`: foreign key to `category.category_id`.
- `visibility_id`: foreign key to `visibility.visibility_id`.
- `task_no`: integer task number within a project.
- `task_year`: non-null integer.
- `name`: non-null string.
- `link`: nullable string for external task pages.

Relationships:

- `project`
- `visibility`
- `category`
- `user_tasks`
- `blocks`

The hybrid property `task_id` returns a string like `<project_id>-<task_no>`.

### `User`

Table: `user`

- `user_id`: integer primary key.
- `name`: non-null string.
- `surname`: non-null string.
- `portrait`: non-null string filename stored under `app/static/team`.
- Relationship: `user_tasks`.

Seed values come from `app/database/team.json`.

### `UserTask`

Table: `user_task`

Composite primary key:

- `user_id`
- `project_id`
- `task_no`

It joins `User` to `Task`, using a composite foreign key to `task(project_id, task_no)` with `ondelete="CASCADE"`.

### `Block`

Table: `block`

Composite primary key:

- `project_id`
- `task_no`
- `block_no`

Fields:

- `block_type`: string used directly to choose the Jinja partial in the project and preview templates.

Each block belongs to one task and can own many texts, images, and videos.

### `Text`

Table: `text`

Composite primary key:

- `project_id`
- `task_no`
- `block_no`
- `text_no`

Fields:

- `content`: non-null string.

### `Image`

Table: `image`

Composite primary key:

- `project_id`
- `task_no`
- `block_no`
- `image_no`

Fields:

- `filename`: non-null string.
- `caption`: non-null string.

Uploaded image files are converted to WebP and saved on disk. The database stores only the generated filename.

### `Video`

Table: `video`

Composite primary key:

- `project_id`
- `task_no`
- `block_no`
- `video_no`

Fields:

- `filename`: non-null string.
- `caption`: non-null string.

Uploaded videos are transcoded to MP4 and saved on disk. The database stores only the generated filename.

## Repository Layer

Database and media helper functions live in `app/database/repositories.py`.

Important functions:

- `commit()`: commits the current database session and rolls back on `IntegrityError`.
- `get_or_404(model, pk)`: wraps `db.session.get()` and aborts with 404 if missing.
- `get_model(model, model_id)`: generic object lookup.
- `list_models(model, sort_column=None)`: returns all rows, optionally sorted by a named model column.
- `update_model(model, pk, **fields)`: updates non-`None` fields on an existing row.
- `delete_model(model, pk)`: deletes one row.
- `reset_db()`: drops and recreates all tables.
- `create_project()`, `create_task()`, `create_user()`, `create_user_task()`, `create_block()`, `create_text()`, `create_image()`, `create_video()`: create model-specific rows.
- `select_text_by_block()`, `select_image_by_block()`, `select_video_by_block()`: retrieve block children ordered by their local index.
- `next_task_no(project_id)`: returns `0` for the first task in a project, otherwise `max(task_no) + 1`.
- `generate_path(item, mode="production")`: builds the project/task/block asset folder path.
- `save_image_file()`: converts an uploaded image to RGB WebP.
- `save_video_file()`: saves an upload to a temporary file, uses ffmpeg to transcode it to MP4, and deletes the temp file.

The generated asset folder structure is:

```text
<upload root>/<project_id>_<Project_Name_With_Underscores>/<task_no_padded_to_3_digits>_<Task_Name_With_Underscores>/
```

Example:

```text
app/static/assets/0888_Design_Atlas/000_Component_Based_Shelters/
```

Task thumbnails are stored in that task folder as:

```text
thumbnail.webp
```

Generated image filenames use the block number and image letter:

```text
00a.webp
00b.webp
10c.webp
```

Generated video filenames use the same pattern but always end in `.mp4`:

```text
00a.mp4
```

## Loader Form Contract

The browser-side loader logic lives in `app/static/js/loader.js`. It dynamically builds block inputs and names fields in a strict nested pattern. The backend depends on these names and parses them with regexes in `app/loader/loader_web.py`.

Block metadata fields:

```text
blocks[<block_index>][blockID]
blocks[<block_index>][blockType]
```

Text fields:

```text
blocks[<block_index>][texts][<text_index>][content]
```

Image fields:

```text
blocks[<block_index>][images][<image_index>][file]
blocks[<block_index>][images][<image_index>][caption]
```

Video fields:

```text
blocks[<block_index>][videos][<video_index>][file]
blocks[<block_index>][videos][<video_index>][caption]
```

The regexes that parse these names are:

- `BLOCK_ID_RE`
- `BLOCK_TYPE_RE`
- `TEXT_RE`
- `IMG_FILE_RE`
- `IMG_CAP_RE`
- `VIDEO_FILE_RE`
- `VIDEO_CAP_RE`

The loader supports moving blocks up/down and removing blocks. After every move or removal, `renumberBlocks()` rewrites all descendant field names from `blocks[old_index]` to `blocks[new_index]` and updates the hidden block id. This is important because the backend sorts by form block index and persists that order as `Block.block_no`.

The supported block types are:

- `single-text`
- `single-image`
- `two-images`
- `three-images`
- `four-images`
- `one-image-one-text-right`
- `one-image-one-text-left`
- `one-image-one-text-portrait-right`
- `one-image-one-text-portrait-left`
- `single-video`

The loader enforces word limits in the browser:

- `single-text`: 200 words.
- Mixed image/text blocks: 50 words.

It also includes:

- A new-project/existing-project toggle. New project fields are hidden and disabled unless the selected project option is `new`.
- Duplicate project code validation using the existing `<option>` values in the project selector.
- A content type selector. `upload_new` shows block upload controls; `link_page` hides block controls and shows an external link input.
- A searchable people selector. Selected people are rendered as chips containing hidden repeated `person_ids` inputs.

## Content Processing

Production submission and preview generation share the same conceptual parsing, but differ in persistence.

### Production Submit

`POST /loaded` creates real database rows and saves normalized media.

The route first creates project/task/user-task/thumbnail records and folders. Then it builds dictionaries/lists from `request.form` and `request.files`.

For each block in sorted DOM order:

- `create_block(task_db, block_no, block_type)` creates a `Block`.
- `process_content_blocks()` checks every submitted text/image/video key against the current block.
- If a text key belongs to the block, `create_text()` stores it.
- If an image key belongs to the block, `save_image_file()` stores a WebP file and `create_image()` stores the DB row.
- If a video key belongs to the block, `save_video_file()` transcodes/stores an MP4 file and `create_video()` stores the DB row.

### Preview

`POST /preview` does not create database rows. It saves raw uploaded preview files under:

```text
<preview root>/<preview_id>/
```

Preview URLs are generated as:

```text
preview/<preview_id>/<secure_original_filename>
```

The returned content objects match the production content shape closely enough to reuse the same Jinja block templates.

## Page Composition

### Base Templates

`base.html` is used by normal pages. It includes:

- Tailwind output CSS.
- Loader, functions, main, home, and project JavaScript modules.
- GSAP and ScrollTrigger CDN scripts.
- `header.html`.
- Page content block.
- `footer.html`.

`base_home.html` is used by home/projects style pages. It includes:

- Tailwind output CSS.
- `functions.js`, `main.js`, and `home.js`.
- p5.js CDN script.
- Page content block.
- `footer.html`.

Unlike `base.html`, `base_home.html` does not include the header.

### Home Page

`home.html` extends `base_home.html`.

It uses a fixed full-screen video hero with the Design Atlas logo overlaid. As the user scrolls toward the project grid, `home.js` fades out both the logo and video based on the position of the grid.

The featured work section includes `project_thumbs.html`, fed by the first nine tasks returned from the database. It uses responsive Tailwind grid classes.

The capabilities section contains an empty `#capabilities-graph` element. `capabilities.js` attaches a p5 canvas to it, generates ten labeled circles, relaxes them to reduce overlap, colors circles on hover, and opens a configured URL when clicked.

The team section includes `team_thumbs.html`, fed by seeded users and static portraits under `app/static/team`.

### Projects Page

`projects.html` extends `base_home.html` and renders the same thumbnail grid, but for all tasks.

### Project Page

`project.html` extends `base.html`.

It renders task metadata above the content:

- Project code and task year.
- Client and collaborators.
- Task name.

It then iterates over `content`. For each block, it passes local variables into a Jinja include:

- `images`
- `captions`
- `images_with_captions`
- `texts`
- `videos_with_captions`

The include file is chosen by `block.type`.

### Preview Page

`preview.html` mirrors the project page rendering but labels the page as `PREVIEW` and uses the preview content list.

## Content Block Templates

Block templates live under `app/templates/blocks`.

The same block partials are reused by saved project pages and preview pages.

Current block behavior:

- `single-text.html`: centered max-width text column; renders all `texts` as italic paragraphs.
- `single-image.html`: full-width image stack; each image has a caption below.
- `two-images.html`: responsive one/two column grid; each image is aspect-video with a caption.
- `three-images.html`: horizontal flex row of three equal-width images with captions.
- `four-images.html`: two-column grid of aspect-video images with captions.
- `one-image-one-text-left.html`: landscape image area on the left using 75% width and text on the right using 25% width.
- `one-image-one-text-right.html`: text on the left using 25% width and landscape image area on the right using 75% width.
- `one-image-one-text-portrait-left.html`: portrait image column on the left and centered text on the right.
- `one-image-one-text-portrait-right.html`: centered text on the left and portrait image column on the right.
- `single-video.html`: full-width video player with captions.
- `default.html`: fallback for unrecognized block types.

Each visible block uses the `reveal-block` class. `project.js` uses GSAP ScrollTrigger to animate `.reveal-block` elements from hidden/translated to visible when they enter the viewport, and back again when scrolling upward.

## Thumbnail And Team Grid Behavior

`project_thumbs.html` receives `task_data`, a zip of:

- thumbnail relative path
- project id
- task number
- task name
- category id

Each thumbnail links to `/<project_id>/<task_no>` through `url_for("main.project_generic", ...)`.

`team_thumbs.html` receives `team_data`, a zip of:

- name
- surname
- portrait path

Portrait files are loaded from Flask static paths under `static/team`.

`home.js` applies hover behavior to all `#grid img` elements:

- The hovered image/container scales to `1.08`.
- The hovered card receives a stronger shadow and higher z-index.
- Non-hovered images are desaturated.
- Classes are injected dynamically via a generated `<style>` block.

## Seed Data

Seeding logic lives in `app/database/seed.py`.

`seed_db(mode="production")`:

1. Creates an app with the requested mode.
2. Resets the database.
3. Seeds the base project `0888 / Design Atlas / 2026`.
4. Seeds categories from `capabilities.json`.
5. Seeds visibility values from `visibility.json`.
6. Seeds users from `team.json`.
7. Clears `APP_ASSETS`.

`reset_database(mode="production")` resets the database and clears `APP_ASSETS`.

The asset clearing behavior is marked in comments as development-oriented and should be treated carefully in production.

## Markdown Loader

`app/loader/loader_md.py` is an unfinished script intended to load projects from Markdown folders under `scripts/markdown_tasks`.

It can:

- Find leaf folders.
- Read `input.md`.
- Parse top-level `#` sections into project/task metadata and content blocks.
- Classify content blocks as text/image/video combinations.
- Extract Markdown image filenames and video filenames written as `VIDEO <filename>`.

However, the main import/create flow is incomplete and currently mismatched with the current `create_task()` signature. Treat this file as legacy or work-in-progress rather than production behavior.

## Important Current Quirks To Preserve Or Fix Intentionally

- The app conceptually renders tasks, not projects. URLs include both `project_id` and `task_no`.
- `Task.task_no` starts at `0` for each project, and folder names use a three-digit padded task number.
- If a task has no blocks, the project route redirects to the task's external link.
- The catch-all asset route is broad. It serves uploaded assets from either preview or production upload roots depending on whether the path starts with `preview/`.
- Preview media is saved with secure original filenames and is not transcoded or converted. Production media is normalized to WebP/MP4.
- The `single-video.html` template emits `type="video/webm"` even though production videos are saved as `.mp4`. This should be fixed if video playback is a priority, but it is the current implementation detail.
- The portrait block templates refer to `{{ caption }}` even though they iterate only over `images`, not `images_with_captions`. Captions may not display correctly there.
- `main.js` and `functions.js` assume legacy RAG DOM elements (`#input`, `#send`, `#messages`) and disabled RAG routes exist. On pages without those elements, this can cause JavaScript errors unless guarded.
- `create_text()` returns the `Text` class rather than the created `text` instance. The current code does not rely on the return value.
- `create_project_ui()` manually filters all blocks instead of querying by task. Preserve the output behavior, but a cleaner implementation could query blocks directly and order by `block_no`.
- `seed_db()` clears `APP_ASSETS` regardless of mode argument, which is risky outside development.

## Minimal Reimplementation Checklist

To recreate the app in another repo:

1. Build a Flask app factory with mode-based config and a global SQLAlchemy extension.
2. Define the same ORM schema, especially composite primary keys for `Task`, `UserTask`, `Block`, `Text`, `Image`, and `Video`.
3. Implement repository helpers for CRUD, block child selection, task numbering, asset path generation, WebP image saving, and MP4 video transcoding.
4. Implement routes for `/`, `/projects`, `/<project_id>/<task_no>`, `/loader`, `/preview`, `/loaded`, and asset serving.
5. Recreate the loader form field naming contract exactly, because the backend parser depends on it.
6. Recreate the content list shape used by project/preview templates:

```python
{
    "type": block_type,
    "images": img_paths,
    "captions": img_captions,
    "images_with_captions": list(zip(img_paths, img_captions)),
    "videos_with_captions": list(zip(vid_paths, vid_captions)),
    "texts": text_contents,
}
```

7. Recreate the Jinja block templates and route selection by `block.type`.
8. Compile Tailwind to `app/static/dist/output.css`.
9. Include static home/team assets and seed JSON data or replace them with equivalent records/assets.
10. Decide whether to preserve or clean up the known quirks listed above.
