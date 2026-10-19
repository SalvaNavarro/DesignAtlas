# Project page assembly and external-link behavior

This document explains how project pages (per-task pages) are constructed from database content in the codebase, including the block-driven rendering pipeline, asset path resolution, and the behavior when a `link` (external URL) exists on the task row.

Summary
-
- Project pages are assembled server-side by collecting `Block` rows for a given `(project_id, task_no)`, converting each block into a standardized content object (type + images/videos/texts), and rendering the appropriate block template (Jinja include) for each block in `project.html`.
- If no blocks (no content) are found for the task, the route will redirect to the `task.link` URL. This is how tasks that point to external pages are handled: the project page delegates to the external link when there's no assembled content.

Entry points
-
- Route: `main.project_generic` in `app/routes/main.py` handles requests to `/<project_id>/<task_no>`.
  - It builds `task_id = (project_id, task_no)` and calls `create_project_ui(task_id)`.
  - Behavior: if `content` is truthy (non-empty), it renders `app/templates/project.html` with `task_metadata` and `content`; otherwise it redirects to `task_metadata["t_link"]`.

How `create_project_ui` builds content
-
Location: `app/routes/components.py::create_project_ui`

1) Fetch task and project metadata
  - Calls `get_model(Task, task_id)` to load the `Task` row.
  - Pulls `task.name`, `task.task_year`, `task.link` and project fields (name, project_id, client, collaborators). `task_year` may remain available as data for compatibility, but it should not be displayed on the Task Detail Page.
  - Builds `task_metadata` dict with keys: `p_name`, `p_code`, `t_name`, `p_client`, `p_collaborators`, `t_year`, `t_link`. The presence of `t_year` is not a display requirement; Task Detail Page UI should omit year metadata.

2) Determine asset path
  - Calls `generate_path(task)` (via `app/database/repositories.py`) to get the filesystem path for the task's folder.
  - Converts the absolute path to a relative path used by templates using `get_relative_path(path)` which computes a path relative to `current_app.config['UPLOAD_FOLDER']`.
  - The code then uses `(rel_path / filename).as_posix()` to produce `src` strings used in templates.

3) Collect blocks
  - The current implementation obtains all blocks via `all_blocks = list_models(Block)` and then filters them in Python:
    ```py
    blocks = [block for block in all_blocks if block.project_id == project_id and block.task_no == task_no]
    ```
  - Note: This is a client-side filtering over the in-memory list of all blocks; it works but is inefficient for large DBs.

4) For each block found, assemble content elements
  - For each `block`:
    - `type = block.block_type` (string that maps to an include file in `app/templates/blocks/`).
    - `texts = select_text_by_block(block)` returns `Text` rows for this block. The code extracts `text.content` for each.
    - `images = select_image_by_block(block)` returns `Image` rows; the code builds `img_paths` as `[(rel_path / img.filename).as_posix() for img in images]` and `img_captions` as `[img.caption for img in images]`.
    - `videos = select_video_by_block(block)` and `vid_paths`, `vid_captions` are built similarly.
    - The code then appends to `content` a dictionary with keys:
      - `type`: e.g., `single-image`, `two-images`, `single-text`, etc.
      - `images`: list of image `src` strings
      - `captions`: list of image captions
      - `images_with_captions`: `list(zip(img_paths, img_captions))`
      - `videos_with_captions`: `list(zip(vid_paths, vid_captions))`
      - `texts`: list of text `content` strings

5) Return
  - `create_project_ui` returns `(task_metadata, content)`.

Template mapping and rendering
-
- `app/templates/project.html` iterates `for block in content` and, using `{% with %}`, sets `images, captions, images_with_captions, texts, videos_with_captions` and includes the corresponding block template depending on `block.type`.
- The mapping is explicit via `if/elif` chains. Known mappings include:
  - `single-text` -> `blocks/single-text.html`
  - `single-image` -> `blocks/single-image.html`
  - `two-images`, `three-images`, `four-images` -> respective block files
  - `one-image-one-text-left/right`, `one-image-one-text-portrait-left/right` -> respective portrait/side variants
  - `single-video` -> `blocks/single-video.html`
  - default -> `blocks/default.html`

Asset URL resolution and serving
-
- All image/video `src` values are created as POSIX paths relative to the configured `UPLOAD_FOLDER` (via `get_relative_path` + `.as_posix()`).
- The templates use `url_for('main.uploaded_assets', filename=image)` to resolve the public URL for those assets.
- `main.uploaded_assets` route maps requests to either the `PREVIEW_FOLDER` (when filename starts with `preview/`) or `UPLOAD_FOLDER`, and uses `send_from_directory` to serve the file.

External link behavior
-
- The `Task` DB model includes a `link` field (used as an external URL). The server behavior is:
  - If `content` (the assembled block list) is non-empty, render the project page at `/<project_id>/<task_no>` using the blocks.
  - If `content` is empty, redirect the request to the URL in `task_metadata['t_link']` (which is `task.link`).
- This means the app treats `link` as a fallback redirect when there is no assembled content in the DB. Tasks that have both content and a `link` will render their content; the `link` is ignored for the in-app page.

Edge cases & notes
-
- If `task.link` is empty or invalid and `content` is empty, `project_generic` will attempt `redirect(task_metadata['t_link'])`. Redirecting to an empty string or None can cause errors. The code currently does not guard for missing/blank `t_link` before redirecting; consider adding a safe fallback (e.g., redirect to home or render a 404).
- Filtering blocks: the implementation loads all `Block` rows with `list_models(Block)` and filters in Python. It would be better to query only blocks matching the `(project_id, task_no)`.
- `images_with_captions` is a zipped list of tuples `(src, caption)`. Some templates iterate `images` vs `images_with_captions` inconsistently; standardize the content shape when migrating.
- Previews: the loader preview functionality (`/preview`) builds a preview payload from form data; the `project.html` block include mapping is reused for previews if the server provides the same `content` shape.

Recommendations for React migration
-
- The server should expose a JSON representation of a task's page (either per-task API endpoint or static JSON payload) using the `content` shape described earlier:
  ```json
  {
    "task_metadata": {"p_code":"...","t_name":"...","t_link":"..."},
    "content": [
      {"type":"single-image", "images":[{"src":"/assets/...","caption":"..."}]},
      {"type":"single-text", "texts":["...text..."]}
    ]
  }
  ```
- Client routing: for React, prefer the server to return the JSON and let the client decide whether to redirect to `t_link` or render content. The current server-side redirect behavior (redirect when no content) can be reproduced by the client: fetch JSON, if `content` empty and `t_link` present do `window.location.href = t_link`.
- Maintain the block type -> component mapping used by `project.html`.

Quick checklist to make behavior explicit
-
- Data provider (server): return `task_metadata` + `content` JSON for a task.
- Client (React): fetch JSON for `/<project_id>/<task_no>`, then
  - If `content` contains blocks: render block components.
  - Else if `task_metadata.t_link` is present: redirect to external link.
  - Else: show a friendly 404 or fallback page.

References in repo
-
- `app/routes/components.py::create_project_ui` — content assembly
- `app/templates/project.html` — block include mapping and render order
- `app/database/repositories.py::generate_path` and `save_image_file` — asset path generation and storage
- `app/routes/main.py::project_generic` — routing/render/redirect logic


End of document.
