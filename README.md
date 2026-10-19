# Design Atlas

Design Atlas is a content management system (CMS) for architectural projects, with AI search over published content. This repository presents a de-branded version of a real application currently being developed as an internal tool. It brings content authoring, media management, draft review, and publication into one application, then helps visitors discover relevant work through natural-language questions and cited answers.

## Main menu and search
Main menu features a full screen grid with pagination, pulling content from a sqlite database. The search feature combines AI search (under development, only includes one sample article) and a fallback keyword search.

<p align="center">
  <img src="preview/preview01.gif" width="800">
</p>

## Content creation and management
Basic content management is included, so that users can upload their work to the platform. Draft creation and editing is supported.

<p align="center">
  <img src="preview/preview02.gif" width="800">
</p>

## What the app does

- **Create and edit project content:** use the Content loader to assemble task pages from ordered text, image, and video blocks, with project details and contributor credits.
- **Manage the publishing workflow:** save Drafts, reopen unfinished work, Preview changes, and publish new content or edits to existing Production Tasks. Draft Media stays separate from published media until publication.
- **Browse published work:** explore a visual Home Work Grid and open individual task pages. Cards support images, animated GIFs, and video thumbnails with reduced-motion posters.
- **Search with AI:** ask questions about indexed content through Home Chat. The retrieval augmented generation (RAG) prototype uses Azure AI Search and optional Azure OpenAI generation to return answers with source citations and matching published work.
- **Search without Azure:** Keyword Retrieval searches published content locally and can serve as a fallback when Azure is unavailable.

The public demo contains fifteen fictional architectural projects and one Sample RAG project. The fictional projects use AI-generated images; the Sample RAG photograph has a subtle local colour adjustment.

## Technical overview

| Area | Implementation |
| --- | --- |
| Frontend | React 19, TypeScript, Vite |
| Backend | Python, Flask, SQLAlchemy, Flask-Migrate |
| Persistence | SQLite for local development; structured project, task, and content-block records |
| Editorial workflow | JSON Draft snapshots, staged media, and atomic publication into the published content model |
| AI search | Azure AI Search, optional Azure OpenAI answer generation, source citations, and Keyword Retrieval Fallback |
| Media | Pillow image processing and FFmpeg video encoding and poster generation |
| Verification | pytest, Vitest, React Testing Library, and Playwright |
| Deployment | PowerShell automation for Windows IIS, versioned releases, and rollback |

The CMS is the core application; AI search builds on its published content model. Indexing uses task content and media captions rather than a separate set of project summaries. Publishing content and refreshing the Azure index are separate operations.

For implementation details, see the [RAG architecture walkthrough](docs/architecture/rag-walkthrough.md) and [architecture decisions](docs/adr/).

## Development approach

Development combines hands-on engineering with AI-assisted workflows for feature implementation, debugging, testing, and documentation, with changes reviewed and validated before integration.

## Run locally

The supplied setup and launcher scripts target Windows and PowerShell. You need Git, Node.js with npm, GNU Make for the `make` commands, and [uv](https://github.com/astral-sh/uv) for the Python environment. The project requires Python 3.13 or newer; the backend setup script targets Python 3.13.

### 1. Install dependencies

From the repository root:

```powershell
make setup-env
```

If Make is unavailable, run the equivalent scripts:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup_uv.ps1 -IncludeDevDependencies
powershell -ExecutionPolicy Bypass -File scripts/setup_vite.ps1
```

### 2. Configure the local demo

Create a `.env` file in the repository root. Azure credentials are not required to explore the CMS or use Keyword Retrieval:

```dotenv
APP_ENV=development
RAG_BACKEND=local
RAG_AZURE_ENABLED=false
RAG_GENERATION_ENABLED=false
LOADER_PASSWORD=demo
```

The default loader password in `backend/config.py` is `demo`; `LOADER_PASSWORD` overrides it. The shared password gate is intended for the demo. Public hosting needs proper authentication and access controls.

Local `.env` files, databases, runtime media, and workspace artifacts are excluded from source control. Keep credentials in your private environment.

### 3. Load sample content and start the app

**Seeding resets the configured local database.** Use a disposable local database before running:

```powershell
make seed-db
make run
```

Open **http://127.0.0.1:5173**. The Flask backend runs at **http://127.0.0.1:5000**. The launcher starts both servers in separate terminals.

Without Make, use:

```powershell
$env:APP_ENV='development'
.venv\Scripts\python.exe -m devtools.db_populate.run_loader_web
powershell -ExecutionPolicy Bypass -File scripts/run_local.ps1
```

Seeding loads the person in `backend/team.json` and all sixteen sample tasks through the normal loader API. Each folder in `devtools/db_populate/` owns its metadata and media. Image-generation prompts are recorded in `devtools/db_populate/image-prompts.json`.

To explore the editorial workflow, open the Content loader, enter the configured password, and create a Draft or edit an existing Production Task.

### Optional: enable Azure AI search

Supply your own Azure resources and private environment configuration. Azure search requires an index and the repository's preflight configuration; generated answers additionally require an Azure OpenAI deployment. Seeding the demo does not create or update an Azure index, and cloning this repository does not provide access to any Azure account.

See the [RAG demo runbook](docs/architecture/rag-demo-runbook.md), [index synchronisation runbook](docs/architecture/rag-sync-runbook.md), and [answer generation runbook](docs/architecture/rag-generation-runbook.md). Azure usage may incur charges. The Sample RAG task retains project `9999`, task `0`; Azure search results depend on the index you configure.

## Tests

Backend and script tests:

```powershell
make test
```

Frontend unit tests and production build:

```powershell
cd frontend
npm run test
npm run build
```

Playwright browser tests are available through `npm run test:e2e` from `frontend/`. Video encoding tests require a compatible FFmpeg installation; see the [video thumbnail guide](docs/video-thumbnails.md).

## Optional Windows IIS deployment

Deployment is separate from running the local demo. Configure your own server with `DESIGN_ATLAS_SERVER` or pass `-ComputerName` to the deployment script; server and share names in the documentation are placeholders.

```powershell
make deploy-dev
# Or deploy to the production site:
make deploy-prod
```

The installer creates a timestamped release with its own Python environment, preserves shared data, updates the `current` junction, and configures IIS. Development and production targets use `design-atlas-dev` and `design-atlas` folders. Deployment scripts also provision and verify FFmpeg before switching releases.

See the [video thumbnail and FFmpeg guide](docs/video-thumbnails.md) for provisioning, offline installation, encoding limits, and media behaviour, and the [backup routine](docs/routines/backup.md) for shared-data backups.
