# Web Loader Usage

This document explains how editors use the planned React web loader interface to add project task content to Design Atlas.

## Access

Open the loader at:

```text
/loader
```

The temporary shared loader password is:

```text
atlas-demo
```

This password gate is intentionally simple for the first implementation. It should be replaced by proper user authentication and role-based permissions before the loader is used in a wider production setting.

## What The Loader Creates

The loader creates a task under an existing or new project. A task can either contain uploaded local content blocks or point to an existing external web page.

When a local-content task is submitted, the backend saves:

- the project, if a new project was selected
- task metadata
- selected team member links
- a thumbnail image
- ordered content blocks
- uploaded images and videos in the task asset folder

The loader submits data to the backend with the existing multipart loader contract used by `/api/preview` and `/api/tasks`.

## Project Setup

At the top of the loader, choose one of the existing projects from the project selector.

To create a new project, choose the add-new-project option and fill in:

- project code
- project name
- project year
- client, if applicable
- collaborators, if applicable
- confidential setting

The loader should check whether a new project code already exists before allowing submission.

## Task Metadata

Every submitted task needs:

- task name
- task year
- visibility
- category
- at least one selected team member
- thumbnail image

Team members are selected with the people search field. Selecting a person adds them to the selected team list. Remove a selected person if they should not be attached to the task.

## Content Type

Choose the task content type:

- Upload new content: build the task page from text, image, and video blocks.
- Link to existing web page: provide an external URL for a ready-made page.

For uploaded content, use the block builder to add page sections. For linked content, enter the external link and double-check that it opens correctly.

## Content Blocks

Use the add-block control to insert blocks into the task page. Blocks can be moved up, moved down, or removed before preview or submission.

The current supported block types are:

- single text block
- single image block
- two image block
- three image block
- four image block
- one landscape image on the right with one text block
- one landscape image on the left with one text block
- one portrait image on the right with one text block
- one portrait image on the left with one text block
- single video block

Each image and video field can include a caption. The block order shown in the loader is the order that will be saved and rendered on the task page.

## Preview

Use Preview before final submission.

Preview posts the same form data to:

```text
/api/preview
```

The frontend opens the preview in a new tab at:

```text
/preview
```

Preview media is saved temporarily under the preview asset area and returned to the frontend as `/preview-assets/...` URLs. The preview page should render the same content block layout used by saved task pages.

## Submit

When the content is ready, submit the project.

Final submission posts the loader data to:

```text
/api/tasks
```

On success, the backend creates the task, saves uploaded media, stores database rows for blocks/text/images/videos, and returns the created task details. The frontend should then navigate to the new task page:

```text
/tasks/{projectId}/{taskNo}
```

## Notes For Editors

- Preview first, especially after reordering blocks.
- Keep captions concise and descriptive.
- Use portrait block types for portrait images paired with text.
- Use landscape block types for wide images paired with text.
- If an uploaded file is wrong, replace it before previewing or submitting.
- The shared password is temporary and should not be treated as long-term access control.
