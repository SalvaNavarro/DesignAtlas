# Design Atlas

## Description

Design Atlas is a content management system (CMS) for browsing and managing architectural projects.

Content will be organised as posts containing text, metadata, images, videos, and other project-related assets. Users with the appropriate permissions will be able to create, edit, and publish new content.

## Stack

### Frontend

* Typescript
* React
* Tailwind CSS
* Vite

### Backend

* Flask
* SQLAlchemy
* Flask-Migrate (Alembic)
* SQLite

The application will use SQLAlchemy so that the database can be migrated to PostgreSQL or SQL Server in the future if required.

## Development Environments

### Frontend Environment

Frontend dependencies will be managed through `package.json` and installed into the `node_modules/` folder.

Vite will provide:

* The frontend development server
* Hot module replacement
* The production build process

### Backend Environment

The Flask backend will use a Python virtual environment located in `.venv/` at the project root.

The environment and dependencies will be managed using **uv**, with:

* `pyproject.toml`
* `uv.lock`

## Server

The application will be hosted on the IIS server **YOUR_SERVER** on the local network.

The server is configured to serve Flask applications through **wfastcgi**, following these deployment guidelines:

https://medium.com/@dpralay07/deploy-a-python-flask-application-in-iis-server-and-run-on-machine-ip-address-ddb81df8edf3

## Automation

A `Makefile` will contain the main development and deployment commands.

### Deployment

The deployment process will be initiated by:

```text
scripts/remote_install.ps1
```

The default deployment target will be:

```text
YOUR_SERVER
```

The deployment script will be responsible for:

* Building the frontend
* Creating a new application release
* Creating a dedicated Python virtual environment for the release
* Installing Python dependencies using `uv`
* Preserving shared user data
* Archiving the previous release
* Updating the production application

## Development-Side Architecture

To maintain a smooth development experience, the local project structure will be:

```text
root/
|-- app.py
|-- .venv/
|-- node_modules/
|-- backend/
|   `-- ...
|-- frontend/
|   `-- ...
|-- shared/
|   |-- assets/
|   |-- preview_assets/
|   |-- uploads/
|   |-- backups/
|   `-- logs/
|-- scripts/
|   `-- ...
|-- specs/
|   `-- ...
|-- local.sqlite3
|-- pyproject.toml
|-- uv.lock
|-- package.json
`-- ...
```

The root-level `app.py` file will act as the application entry point.

## Application Environments

### Development

The development environment will use:

* Flask debug mode
* The Vite development server
* A local development database (`local.sqlite3`)
* A local assets directory
* A development-specific configuration

### Production

The production environment will use:

* Flask debug mode disabled
* A compiled React frontend
* A shared production database
* Shared production asset storage
* IIS
* wfastcgi
* Production-specific configuration

Application configuration should be provided through environment variables or IIS FastCGI environment settings rather than hard-coded paths.

Example configuration:

```text
DATABASE_PATH=C:\inetpub\sites\design-atlas\shared\data\design-atlas.sqlite3
ASSET_ROOT=C:\inetpub\sites\design-atlas\shared\assets
PREVIEW_ASSETS_ROOT=C:\inetpub\sites\design-atlas\shared\preview_assets
UPLOAD_FOLDER=C:\inetpub\sites\design-atlas\shared\uploads
LOG_ROOT=C:\inetpub\sites\design-atlas\shared\logs
APP_ENV=production
```

Sensitive values, such as secret keys, must not be committed to source control.

## Server-Side Architecture

The application code will be updated and deployed frequently.

However, user-generated content must remain outside individual application releases. This includes:

* Uploaded images
* Uploaded videos
* Documents
* Database files
* Logs
* Backups

Persistent data must be stored in a shared location that is not modified or replaced by the deployment process.

The proposed server-side structure is:

```text
root/
|-- shared/
|   |-- assets/
|   |-- preview_assets/
|   |-- uploads/
|   |-- data/
|   |   `-- design-atlas.sqlite3
|   |-- backups/
|   `-- logs/
|-- releases/
|   |-- 20260721_122536/
|   |   |-- .venv/
|   |   |-- backend/
|   |   |   `-- ...
|   |   |-- frontend/
|   |   |   `-- dist/
|   |   |-- app.py
|   |   |-- pyproject.toml
|   |   |-- uv.lock
|   |   `-- ...
|   `-- 20260723_131338/
`-- current -> releases/20260723_131338
```

Each application release will contain:

* Its own application code
* Its own Python virtual environment
* Its own locked Python dependencies
* Its own compiled frontend files

This makes every release self-contained and avoids dependency conflicts between versions.

The application will access the shared database, assets, logs, and backups through configuration values rather than storing them inside the release folder.

## Frontend Production Build

The production server does not need the frontend `node_modules/` directory.

The React frontend will be compiled using Vite into:

```text
frontend/dist/
```

Only the compiled frontend files will be included in the production release.

The frontend build should preferably happen on the development machine or deployment machine before the release is copied to the server.

## Python Virtual Environments

Each release will contain its own `.venv/` directory.

Example:

```text
releases/
|-- 20260721_122536/
|   `-- .venv/
`-- 20260723_131338/
    `-- .venv/
```

This ensures that each release uses the dependency versions defined by its own `uv.lock` file.

A release can therefore be restored without depending on a shared virtual environment that may have been updated by a later deployment.

Dependencies should be installed using a locked environment command such as:

```powershell
uv sync --frozen
```

## Database

The initial production database will use SQLite.

The production database file will be stored outside the release folders:

```text
shared/data/design-atlas.sqlite3
```

SQLite is suitable for the initial version of the application, provided that:

* The number of concurrent users remains relatively low
* Concurrent database writes are limited
* The IIS configuration does not create unnecessary competing application processes
* Regular database backups are performed

SQLAlchemy will be used as the database abstraction layer so that the application can migrate to PostgreSQL or SQL Server if required.

## Database Migrations

Database schema changes will be managed using Flask-Migrate and Alembic.

Migration files will be included in the application source code.

A deployment that contains database changes should run the required database migration before the new release becomes active.

For example:

```powershell
flask db upgrade
```

Database migrations must be tested before being applied to the production database.

A database backup should be created before running production migrations.

## Deployment Process

Each deployment will perform the following steps:

1. Build the React frontend (skip for now, since this has still not been developed).
2. Create a timestamped release folder under `releases/`.
3. Copy the application files into the new release.
4. Copy the application files into the new release.
5. Create a release-specific `.venv/`.
6. Install Python dependencies from `uv.lock` using `uv sync --frozen --no-dev`.
7. Copy the compiled frontend files into `frontend/dist/`.
8. Run any required database migrations.
9. Verify that the application can be imported and started.
10. Update the `current` junction to point to the new release.
11. Restart or recycle the IIS application pool.
12. Keep the `shared/` directory unchanged.

Example archived release name:

```text
20260723_131338
```

The timestamp format will be:

```text
YYYYMMDD_HHMMSS
```

## Rollback Process

A rollback will restore a previous timestamped release as the active `current` release.

Because every release contains its own:

* Application code
* Python virtual environment
* Dependency lock file
* Compiled frontend

A previous release can be restored without reinstalling dependencies.

Database compatibility must still be considered when rolling back after database migrations.

For migrations that cannot be safely reversed, the deployment process may also need to restore a matching database backup.

## Shared Data

The `shared/` folder will never be deleted or overwritten by the deployment script.

Its structure will be:

```text
shared/
|-- assets/
|-- preview_assets/
|-- uploads/
|-- data/
|   `-- design-atlas.sqlite3
|-- backups/
`-- logs/
```

### Assets

The `assets/` directory will contain user-uploaded files such as:

* Images
* Videos
* Documents
* Thumbnails
* Other media

### Preview Assets

The `preview_assets/` directory will contain draft-only preview media that should
remain separate from live published assets.

### Uploads

The `uploads/` directory will contain raw uploaded files before they are
validated, transformed, or moved into their final asset locations.

### Data

The `data/` directory will contain the production database.

### Backups

The `backups/` directory will contain database backups and any other persistent-data backups required by the application.

### Logs

The `logs/` directory will contain application and deployment logs.

## Release Architecture

The active `current/` path is a Windows directory junction.

The junction would always point to the active timestamped release.

Example:

```text
root/
|-- shared/
|   |-- assets/
|   |-- preview_assets/
|   |-- uploads/
|   |-- data/
|   |   `-- design-atlas.sqlite3
|   |-- backups/
|   `-- logs/
`-- releases/
    |-- 20260721_122536/
    |   |-- .venv/
    |   |-- backend/
    |   |-- frontend/
    |   |   `-- dist/
    |   |-- app.py
    |   |-- pyproject.toml
    |   `-- uv.lock
    |-- 20260723_131338/
    |   |-- .venv/
    |   |-- backend/
    |   |-- frontend/
    |   |   `-- dist/
    |   |-- app.py
    |   |-- pyproject.toml
    |   `-- uv.lock
    `-- current -> 20260723_131338
```

This allows deployments and rollbacks to be performed by updating the junction rather than copying or renaming complete release directories.

## Initial CMS Requirements

The initial CMS should support the following functionality:

* User authentication
* User roles and permissions
* Creating content
* Editing content
* Deleting content
* Draft and published states
* Uploading assets
* Associating assets with posts
* Categories
* Tags
* Searching and filtering content
* Recording creation and modification dates
* Recording the user responsible for changes

A possible initial data model could include:

```text
User
Post
Category
Tag
Asset
PostAsset
PostTag
```

## Upload Management

The application should define:

* Permitted file types
* Maximum upload sizes
* Asset naming rules
* Duplicate file handling
* Asset deletion behaviour
* Thumbnail generation
* Video handling
* Access permissions

Uploaded files must never be stored inside a release directory.

## Backup Strategy

The production database should be backed up regularly.

At minimum, a database backup should be created:

* Before every database migration
* Before major deployments
* On a regular scheduled basis

Uploaded assets should also be included in the server backup strategy.

Backups should be stored separately from the live database and assets.

## Logging and Error Handling

The production application should record:

* Application errors
* Failed login attempts
* Deployment results
* Database migration results
* File upload errors
* Relevant administrative actions

Production errors should be logged without exposing debug information to users.


