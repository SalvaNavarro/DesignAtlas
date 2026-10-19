# Web loader flow and migration notes

This document describes the browser-based content loader used by the legacy Flask app. It focuses on the UI in [app/templates/loader.html](../app/templates/loader.html), the client-side logic in [app/static/js/loader.js](../app/static/js/loader.js), and the server-side handling in [app/routes/main.py](../app/routes/main.py) and [app/loader/loader_web.py](../app/loader/loader_web.py).

The goal is to preserve the essential behavior when rewriting this flow in TypeScript/React in another repo.

---

## Purpose

The loader allows an editor to:

- create a new project or select an existing one
- create a task under that project
- assign team members to the task
- upload a thumbnail
- define a content block structure for the task
- submit or preview the content

The form submits multipart data to the /loaded route and optionally opens a preview in a new tab via the /preview endpoint.

---

## High-level user flow

### 1. Project selection

The page renders a form with:

- select project dropdown
- optional new-project fields when the user chooses "Add new project"
- task metadata fields
- visibility/category dropdowns
- team-member selector
- content block builder

The relevant form structure is in [app/templates/loader.html](../app/templates/loader.html):

- `project_select` is the main selector
- `newProjectFields` is shown only when `project_select === "new"`
- `existingProjectFields` is used when selecting an existing project
- `content_type` switches between upload mode and external link mode

### 2. Team-member selection

The UI includes a search box (`personSearch`) and dropdown of users. Selecting a result adds a hidden input like:

- `person_ids=123`

This is later read in the Flask route as `request.form.getlist("person_ids")` and converted to integers.

### 3. Block creation

The form does not pre-render all block fields as static HTML. Instead, the client-side script dynamically adds block sections into the `#blocks` container.

Each block type corresponds to a content layout such as:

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

The UI uses a dropdown called `addBlockType` and an `Add block` button to append block definitions.

---

## Client-side behavior in loader.js

The script in [app/static/js/loader.js](../app/static/js/loader.js) manages several important behaviors.

### A. New project validation

When selecting "Add new project":

- the project code input becomes enabled and required
- the script checks whether the code already exists in the current project list
- a validation error is shown if the code is duplicated
- submission is blocked before the form is sent

This is a helpful UX feature and should be preserved in a React version.

### B. Block creation and renumbering

Every block is built as a DOM fragment. Each block contains:

- a visible title like `Block #1 -> Single text`
- move up/down controls
- remove block button
- hidden metadata inputs:
  - `blocks[<id>][blockID]`
  - `blocks[<id>][blockType]`

The `renumberBlocks()` function reindexes block IDs after additions, deletions, or reordering.

This matters because the backend expects a deterministic zero-based index for each block, and it matches form keys by those indices.

### C. Field naming contract

The client does not send arbitrary JSON. It sends a flat multipart form with nested naming conventions. The contract is very explicit.

Examples:

- `blocks[0][blockID]`
- `blocks[0][blockType]`
- `blocks[0][texts][0][content]`
- `blocks[0][images][0][file]`
- `blocks[0][images][0][caption]`
- `blocks[0][videos][0][file]`
- `blocks[0][videos][0][caption]`

This structure is critical. The backend parser uses regex patterns to match these keys exactly.

### D. Inputs generated per block type

Each builder function creates the exact inputs needed for that block:

- text block: textarea + hidden text id
- image block: file input + caption input
- image+text block: exactly one file and one textarea
- multi-image block: repeated file/caption pairs
- video block: file input + caption input

The generated names respect the nested indexing and are later parsed by `match_block_with_text`, `match_block_with_images`, and `match_block_with_videos`.

---

## Submission route: /loaded

The Flask route in [app/routes/main.py](app/routes/main.py) handles the form submission.

### Step 1: resolve or create project

The route reads:

- `project_select`
- `code`
- `name`
- `year`
- `client`
- `collaborators`
- `confidential`

If `project_select == "new"`, the server creates a new `Project` row with `create_project(...)`.

Otherwise it uses the existing project ID.

### Step 2: create task metadata

The route reads:

- `task_name`
- `task_year`
- `visibility_id`
- `category_id`
- `external_link`

Then it creates a new `Task` row with `create_task(...)`.

It also creates the task folder on disk using `generate_path(task_db)` and `task_folder.mkdir(...)`.

### Step 3: assign team members

It reads `person_ids` from the hidden inputs and calls `create_user_task(...)` for each selected user.

### Step 4: upload thumbnail

The uploaded thumbnail is saved to the task folder by the repository layer. This is not directly handled in the template; the upload is part of the same multipart request.

### Step 5: preview or persist content blocks

The route then invokes the content-processing pipeline in [app/loader/loader_web.py](app/loader/loader_web.py):

- it extracts block metadata from request.form
- it extracts uploaded files from request.files
- it matches files/texts to the correct block using regex patterns
- it saves images/videos and stores metadata in the database

---

## Parsing logic in loader_web.py

The parser is deliberately regex-driven.

### Regexes

The module defines patterns such as:

- `BLOCK_ID_RE`
- `BLOCK_TYPE_RE`
- `TEXT_RE`
- `IMG_FILE_RE`
- `IMG_CAP_RE`
- `VIDEO_FILE_RE`
- `VIDEO_CAP_RE`

These match form keys like:

- `blocks[2][blockType]`
- `blocks[2][texts][0][content]`
- `blocks[2][images][0][file]`
- `blocks[2][images][0][caption]`
- `blocks[2][videos][0][file]`

This is the most legacy-specific part of the system. It is not a generic API; it is tightly coupled to the DOM naming architecture.

### Matching behavior

The backend uses:

- `match_block_with_text(...)`
- `match_block_with_images(...)`
- `match_block_with_videos(...)`

These functions:

1. extract the block index and item index from the field name
2. confirm the item is for the correct block
3. generate a deterministic filename
4. save media to the task folder
5. create DB rows in production mode

Examples of generated names:

- `00a.webp`
- `10c.webp`
- `00a.mp4`

The backend writes the files to the task asset folder and then stores only metadata in the database, while the actual binary remains in the filesystem.

---

## Preview flow

The preview functionality is implemented in the same parser/lifecycle.

### Preview route

The `build_preview(req)` function in [app/loader/loader_web.py](app/loader/loader_web.py) takes the posted form data and saves all uploaded image/video files into a temporary preview folder under `PREVIEW_FOLDER`.

It also reconstructs a `content` list with fields such as:

- `id`
- `type`
- `texts`
- `images`
- `images_with_captions`
- `videos`
- `videos_with_captions`

This preview content is then rendered in a temporary preview page. The preview button in [app/templates/loader.html](../app/templates/loader.html) submits the same form with `formtarget="_blank"`.

The preview flow is useful because it lets the editor validate block composition before submitting the real task.

---

## Data model perspective

The form is effectively a serialization of a task payload:

```ts
{
  project: {
    select: string,
    code?: string,
    name?: string,
    year?: number,
    client?: string,
    confidential?: boolean
  },
  task: {
    name: string,
    year: number,
    visibilityId: number,
    categoryId: number,
    externalLink?: string
  },
  people: number[],
  thumbnail: File,
  blocks: [
    {
      id: number,
      type: string,
      texts?: string[],
      images?: Array<{ file: File, caption?: string }>,
      videos?: Array<{ file: File, caption?: string }>
    }
  ]
}
```

In the legacy app, this is flattened into form-field names instead of a structured JSON payload. When rewriting in React, you should normalize it into this shape before submission.

---

## Important migration constraints

### 1. Preserve the nested block contract

The backend expects field names and block indices. If the React rewrite sends a different shape, the server will not parse it without corresponding adapter code.

Best approach:

- keep the same block key structure internally in the front end
- or add a serializer that converts React state into the exact legacy naming scheme before submitting the multipart form

### 2. Do not treat block content as freeform JSON

This is a form-driven editor, not a standard CMS schema. The content is intentionally split by block type and media item index.

### 3. Keep per-block deterministic indexing

After any delete/move/reorder action, the block IDs must be renumbered consistently, otherwise the server will associate media and text with the wrong block.

### 4. Preserve the file naming assumptions

The backend assumes a deterministic naming strategy:

- images: `NNa.webp` / `NNb.webp` / ...
- videos: `NNa.mp4` / `NNb.mp4` / ...

If the React app changes upload handling, it must still map files to the equivalent block/item index and maintain compatible downstream asset behavior.

### 5. Preview should remain a first-class workflow

The preview route is not optional. It is a built-in validation step before final submission and should be kept in the new frontend architecture as either:

- a preview API call that returns a renderable payload
- or a separate staging page generated from the same normalized block state

---

## Recommended React rewrite approach

A good TypeScript/React version should model the form as explicit, typed state rather than raw DOM names.

### Suggested state model

```ts
 type BlockType =
  | 'single-text'
  | 'single-image'
  | 'two-images'
  | 'three-images'
  | 'four-images'
  | 'one-image-one-text-right'
  | 'one-image-one-text-left'
  | 'one-image-one-text-portrait-right'
  | 'one-image-one-text-portrait-left'
  | 'single-video';

 type MediaItem = {
   id: number;
   file: File | null;
   caption: string;
 };

 type ContentBlock = {
   id: number;
   type: BlockType;
   texts: string[];
   images: MediaItem[];
   videos: MediaItem[];
 };
```

### UI structure

Use a form with sections such as:

- project selector
- new project details
- task metadata
- visibility/category
- selected people
- thumbnail upload
- content block list
- add-block controls
- preview submit and final submit

### Serialization strategy

Before sending the request, generate the same flattened multipart keys expected by the legacy backend, or rework the backend to accept JSON. The legacy route is tightly coupled to the legacy field names, so serialization compatibility is the most important migration issue.

---

## Original HTML

{% extends "base.html" %}

{% block content %}

<main class="flex flex-col gap-4 max-w-xl mx-auto mt-20 pb-40">

  <h1 class="text-4xl">Content loader</h1>

  <!-- note: missing form connection to backend database -->

  <form
    class="flex flex-col mt-10 gap-2"
    action="{{ url_for('main.loaded') }}"
    method="post"
    enctype="multipart/form-data"
  >

    <label for="project_select">Select project: *</label>
    <select id="project_select" name="project_select" class="border p-2">
      {% if projects %}
        {% for project in projects %}
          <option value="{{ project.id }}">{{ project.id }} - {{ project.name }}</option>
        {% endfor %}
      {% else %}
        <option value="">No projects available</option>
      {% endif %}
        <option value="new" class="font-bold">Add new project</option>
    </select>

    <div id="newProjectFields" class="flex flex-col gap-2">
      <label>Project code: *</label>
      <input type="text" name="code" title="Job number" placeholder="" required>

      <label>Project name: *</label>
      <input type="text" name="name" title="Project name" placeholder="" required>

      <label>Project year: *</label>
      <input type="number" name="year" title="Year" placeholder="" required>

      <label>Client:</label>
      <input type="text" name="client" title="Client" placeholder="">

      <label>Collaborators:</label>
      <input type="text" name="collaborators" title="Collaborators" placeholder="">

      <label>Confidential: *</label>
      <div class="flex items-center gap-4">
        <label class="flex items-center gap-1">
          <input type="radio" name="confidential" value="true" checked>
          <span>Yes</span>
        </label>
        <label class="flex items-center gap-1">
          <input type="radio" name="confidential" value="false">
          <span>No</span>
        </label>
      </div>

    </div>

    <div id="existingProjectFields" class="flex flex-col gap-2">

      <label>Task name: *</label>
      <input type="text" name="task_name" title="Task title" placeholder="" required>

      <label>Task year: *</label>
      <input type="number" name="task_year" title="Year" placeholder="" required>

      <label for="category">Task visibility (Public or Internal): *</label>
      <select id="visibility" name="visibility_id" class="border p-2">
        {% if visibilities %}
          {% for visibility in visibilities %}
            <option value="{{ visibility.id }}">{{ visibility.name }}</option>
          {% endfor %}
        {% else %}
          <option value="">No visibilities available</option>
        {% endif %}
      </select>

  
      <label for="category">Task category: *</label>
      <select id="category" name="category_id" class="border p-2">
        {% if categories %}
          {% for category in categories %}
            <option value="{{ category.id }}">{{ category.name }}</option>
          {% endfor %}
        {% else %}
          <option value="">No categories available</option>
        {% endif %}
      </select>

      <label>Team members involved: *</label>
      <div class="relative">
        <input id="personSearch" type="text" placeholder="Search people..." class="border p-2 w-full">

        <div
          id="personDropdown"
          class="absolute left-0 right-0 mt-1 border bg-white max-h-56 overflow-auto hidden z-50"
        >
          {% for p in people %}
            <button
              type="button"
              class="person-item block w-full text-left p-2 hover:bg-gray-100"
              data-id="{{ p.id }}"
              data-name="{{ p.name }}"
            >
              {{ p.name }}
            </button>
          {% endfor %}

          {% if not people %}
            <div class="p-2 text-sm text-gray-500">No team members available.</div>
          {% endif %}

        </div>
      </div>

      <div class="mt-2">
        <p class="text-sm text-gray-700 mb-1">Selected team members:</p>
        <div id="selectedPeople" class="flex flex-wrap gap-2"></div>
      </div>

    </div>

    <hr class="mt-10 mb-10">


    <!-- CONTENT -->
    <h2 class="text-2xl font-bold mb-2">Content</h2>

    <!-- TASK THUMBNAIL -->
    <div class="flex flex-col gap-2 w-full">
      <label for="thumbnail">Thumbnail image: *</label>
      <input
        type="file"
        id="thumbnail"
        name="thumbnail"
        accept="image/*"
        class="border p-2 w-full"
        required
      >
    </div>

    <!-- SELECT CONTENT INPUT TYPE -->
    <label for="content_type">Select content type: *</label>
    <select id="content_type" name="content_type" class="border p-2">

        <option value="upload_new">Upload new content</option>
        <option value="link_page">Link to existing web page</option>

    </select>

    <!-- BLOCKS CONTAINER -->
    <div id="blocks" class="mt-4 flex flex-col gap-2"></div>

    <!-- ADD BLOCK BUTTON -->
    <div id="upload_new_blocks" class="flex flex-col gap-4 items-start w-full">
        <label class="font-light" for="addBlockType">Add content by block type:</label>
        <select
            id="addBlockType"
            class="mt-4 font-light border p-2 bg-white text-black w-full"
        >
            <option value="single-text">Add text only block</option>
            <option value="single-image">Add single image block</option>
            <option value="two-images">Add two image block</option>
            <option value="three-images">Add three image block</option>
            <option value="four-images">Add four image block</option>
            <option value="one-image-one-text-right">Add one LANDSCAPE image (right side) + one text block</option>
            <option value="one-image-one-text-left">Add one LANDSCAPE image (left side) + one text block</option>
            <option value="one-image-one-text-portrait-right">Add one PORTRAIT image (right side) + one text block</option>
            <option value="one-image-one-text-portrait-left">Add one PORTRAIT image (left side) + one text block</option>
            <option value="single-video">Add single video block</option>
        </select>
        <button
            type="button"
            id="addBlockButton"
            class="mt-4 font-light border p-2 text-white bg-black w-full"
        >
            Add block
        </button>
    </div>

    <!-- ADD CUSTOM LINK -->
    <div id="link_content" class="flex flex-col gap-2 w-full">
      <label>Specify a link to existing web content if you have a ready-made website:</label>
      <input type="text" name="external_link" title="External link" placeholder="Paste your link here (double check that it works!)...">
    </div>

    <hr class="mt-4 mb-10">

    <!-- ADD PREVIEW BUTTON -->
    <button
      type="submit"
      formaction="{{ url_for('main.preview') }}"
      formmethod="post"
      formtarget="_blank"
      class="mt-4 font-light border p-2 text-white bg-black"
    >
      Preview
    </button>

    <input
      type="submit"
      class="mt-6 border p-2 bg-black text-white font-bold"
      value="Submit project"
    >

  </form>

</main>


{% endblock %}


## Summary

The legacy web loader is a hybrid UI/backend system built around a dynamic block editor and a form-field naming convention that is very specific to the old Flask app. The successful rewrite in React depends on preserving these three rules:

1. model project/task metadata separately from content blocks
2. maintain a deterministic block index schema for each item and media file
3. serialize data into the exact field naming convention expected by the backend, or update the server contract in tandem

That is the main compatibility layer to preserve when migrating this feature to a TypeScript/React application.
