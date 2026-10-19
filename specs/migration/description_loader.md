# Loader flow and migration notes for run_loader_web

## Purpose of this script

The script [scripts/run_loader_web.py](scripts/run_loader_web.py) is a batch/bootstrap entry point for the legacy content loader. Its job is to emulate the browser-based loader form by sending a series of multipart POST requests to the Flask app’s /loaded route, using the seed data modules under [scripts/db_populate](scripts/db_populate).

It is not the main runtime path for end users. Instead, it is a convenience tool for bulk-loading a set of projects/tasks/content into the database and filesystem, especially during development or when rebuilding a local database from scratch.

---

## High-level role in the app

The loader system has three linked responsibilities:

1. Create or reuse database entities such as projects, tasks, users, blocks, texts, images, and videos.
2. Persist uploaded media files into the app’s asset folders.
3. Make those assets available later through the web app’s rendering pipeline.

The flow is split across several modules:

- [scripts/run_loader_web.py](scripts/run_loader_web.py): orchestration entry point
- [app/routes/main.py](app/routes/main.py): HTTP endpoints /loaded, /preview, and asset serving
- [app/loader/loader_web.py](app/loader/loader_web.py): parsing of form fields and matching them to blocks
- [app/database/repositories.py](app/database/repositories.py): database writes and file saving logic
- [app/database/models.py](app/database/models.py): schema for projects, tasks, blocks, texts, images, and videos
- [config.py](config.py): asset base paths and Flask config for development/production
- [scripts/db_populate](scripts/db_populate): seed data modules that define the form payload for each project/task

---

## How run_loader_web works

### 1. Discovery of seed modules

When [scripts/run_loader_web.py](scripts/run_loader_web.py) runs, it walks the directory [scripts/db_populate](scripts/db_populate) recursively and looks for Python files that define a top-level variable named data.

For each discovered module, it:

- imports the module dynamically using importlib
- checks whether it has a data attribute
- appends that data payload to a list called all_data

This means the loader is driven by a collection of small seed modules, one per content set. For example, [scripts/db_populate/mars_habitation/mars_habitation.py](scripts/db_populate/mars_habitation/mars_habitation.py) defines a dict that contains the form values for a project/task, plus a thumbnail file tuple.

### 2. Database reset and app creation

The script first calls seed_db(args.mode), which resets and repopulates the database with base seed data such as categories, visibility settings, and any default users.

It then creates the Flask app via create_app(args.mode), which in turn registers the main blueprint and configures the app for the selected mode.

### 3. Submission loop

Once the app is created, the script loops over every collected payload and posts it to /loaded using Flask’s test client:

- request type: multipart/form-data
- route: /loaded
- purpose: simulate the browser submitting the loader form

This is important because the app’s “real” loader UI is not the primary ingestion mechanism in this codebase; the script uses the same route that the form would use.

---

## What the /loaded route does

The endpoint in [app/routes/main.py](app/routes/main.py) is the main ingestion endpoint.

### Step A: create or resolve the project

The route reads form fields such as:

- project_select
- code
- name
- year
- client
- collaborators
- confidential

If the user selected a new project, the route creates a new Project row using create_project(...). Otherwise it reuses the selected existing project ID.

### Step B: create the task

The route then creates a Task row using create_task(...). That function:

- auto-generates the next task number for the project
- stores task metadata such as year, name, category, visibility, and external link
- commits the row to the database

### Step C: create the task folder on disk

Right after creating the Task record, the route calls generate_path(task_db), which derives a filesystem path from the project/task identity. The default folder structure is:

- project folder: <project_id>_<project_name>
- task folder: <project_id>_<project_name>/<task_no>_<task_name>

This path is used both for media files and for later rendering.

### Step D: save the thumbnail

The thumbnail uploaded in the form is passed to create_thumbnail(...), which saves it as thumbnail.webp inside the task folder.

### Step E: parse content blocks

The route then parses the form fields that describe content blocks. These are not simple flat form values. The legacy loader uses a highly structured naming convention, for example:

- blocks[0][blockID]
- blocks[0][blockType]
- blocks[0][texts][0][content]
- blocks[0][images][0][file]
- blocks[0][images][0][caption]
- blocks[0][videos][0][file]
- blocks[0][videos][0][caption]

The parser extracts:

- block IDs
- block types
- text values
- image/video uploads
- captions

Then it creates Block rows and associates texts/images/videos with the correct task/block.

---

## How media gets into the assets folder

This is one of the most important parts to preserve in a migration.

### File storage entry points

Media persistence is handled in [app/database/repositories.py](app/database/repositories.py), specifically:

- save_image_file(...)
- save_video_file(...)
- create_thumbnail(...)

These functions are called from the loader flow after the form is parsed.

### Directory generation

The path generation logic is centralized in generate_path(...), which uses the project/task identities to produce a predictable folder hierarchy.

The storage location depends on the app mode:

- development/test: assets are saved under [app/static/assets](app/static/assets)
- production: assets are saved under shared/assets (via config values in [config.py](config.py))
- preview mode: files are saved under [app/static/preview](app/static/preview) or the preview path configured in config

This is why the same code can operate differently depending on mode.

### Image saving behavior

When an image file is uploaded:

- the image is opened with Pillow
- it is converted to RGB
- it is saved as a WebP file
- the output filename is derived from the block number and image index, for example:
  - 00a.webp
  - 10c.webp

The DB row stores the filename, caption, and block association.

### Video saving behavior

When a video file is uploaded:

- the upload is written to a temporary file
- ffmpeg transcodes it into a browser-friendly MP4
- the output is saved with a predictable filename such as 00a.mp4
- the DB row stores the filename and caption

This is a legacy assumption that should be made explicit in any refactor: the app expects media files to be pre-processed into WebP/MP4 assets and stored alongside the content.

### Why the assets folder matters

The filesystem is not merely a cache. The app later reads asset paths from the database and constructs URLs relative to the task folder. In other words:

- the database stores metadata and filenames
- the filesystem stores the actual binary files
- the templates rely on those paths to render the project page

This is a critical coupling to preserve if the project is refactored.

---

## How the loader matches form inputs to blocks

The matching logic lives in [app/loader/loader_web.py](app/loader/loader_web.py).

It uses regex-based field names to identify different input types:

- text fields: blocks[<bid>][texts][<idx>][content]
- image upload fields: blocks[<bid>][images][<idx>][file]
- image caption fields: blocks[<bid>][images][<idx>][caption]
- video upload fields: blocks[<bid>][videos][<idx>][file]
- video caption fields: blocks[<bid>][videos][<idx>][caption]

For each uploaded item, the logic:

1. extracts the block index and item index from the field name
2. checks that the item belongs to the matching block
3. creates or saves the media with a deterministic filename
4. stores its metadata in the database

This is one of the most legacy-specific parts of the system. The form field naming is intentionally tied to the DOM structure and is not a general-purpose content format.

---

## How content is later rendered

The data inserted by the loader is not rendered directly from the form submission. Instead, it is read back from the database by [app/routes/components.py](app/routes/components.py).

### Project view rendering

The create_project_ui(...) function:

- loads the Task and Project rows
- finds all Block rows for that task
- for each block loads related Text, Image, and Video rows
- constructs a content structure suitable for the templates
- builds asset paths by combining the task folder path with the stored filenames

These paths are then passed to the Jinja templates in [app/templates/project.html](app/templates/project.html) and [app/templates/preview.html](app/templates/preview.html).

### Asset serving route

The /assets-style route in [app/routes/main.py](app/routes/main.py) serves files from two roots:

- regular uploads: UPLOAD_FOLDER
- preview uploads: PREVIEW_FOLDER

This route accepts a path like preview/<preview_id>/<filename> and resolves it against the preview folder, or accepts a normal asset path from the upload folder.

That means the route is effectively acting as a file server for the generated asset URLs.

---

## Important data model assumptions

The current loader depends on the schema defined in [app/database/models.py](app/database/models.py).

The key points are:

- Project is the top-level container.
- Task belongs to one Project and has its own task number.
- Block belongs to one Task and has a block number and block type.
- Text/Image/Video belong to one Block and are keyed by their position within the block.

The composite keys make the data model very “row-oriented” and tightly tied to this loader’s assumptions. A refactor should probably replace this with a more explicit content model if the system grows beyond this legacy structure.

---

## Seed data structure

Each seed module under [scripts/db_populate](scripts/db_populate) typically defines a dictionary named data with the form fields that the /loaded endpoint expects.

A minimal example looks like this:

- project_select: project ID or new-project selector
- task_name: title of the task
- task_year: year
- visibility_id: visibility reference
- category_id: category reference
- person_ids: user IDs associated with the task
- external_link: optional external link
- thumbnail: a file tuple produced by [scripts/db_util.py](scripts/db_util.py)

The file tuple includes:

- file object
- filename
- MIME type

This is how the loader can “fake” a browser upload without manually submitting the web form.

---

## Migration considerations

If this project is being refactored, the most important things to preserve are:

1. The separation between metadata and binary assets
   - database stores metadata
   - filesystem stores binary files

2. The deterministic folder naming convention
   - project/task-based path generation is currently the source of truth for asset locations

3. The dual-mode asset storage model
   - preview assets and production assets should be treated as distinct concerns

4. The legacy form field contract
   - the current system assumes highly specific field naming and nested block structures

5. The need for a single ingestion pipeline
   - the batch script and the browser route should share the same backend logic rather than each implementing their own parsing behavior

A good migration target would be:

- a domain-level ingestion service that accepts a normalized content payload
- a storage abstraction that handles local files, object storage, or CDN-backed assets
- a persistence layer that writes metadata to the database without embedding every filesystem decision in the route handler
- a clear content model that is independent from the old form field naming convention

---

## In one sentence

The loader script is a batch harness that replays the legacy web form submission flow, creating projects/tasks/blocks and storing uploaded images, videos, and thumbnails into a task-based asset folder structure that is later read back by the project rendering pipeline.
