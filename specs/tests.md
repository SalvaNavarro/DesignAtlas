# Test Strategy

## Backend TDD Strategy

The backend test suite should be fast enough to run constantly during development. The default target should finish in seconds, use isolated temporary SQLite databases, avoid IIS, avoid the network, and avoid real media conversion unless a test is explicitly marked as slower integration coverage.

The main goal is to support TDD:

1. Write a small failing test for the next behavior.
2. Implement the smallest backend change that makes it pass.
3. Refactor while keeping the test green.
4. Add broader integration tests only when behavior crosses module boundaries.

## Test Layout

Use this structure:

```text
tests/
  backend/
    conftest.py
    test_app_factory.py
    test_api_health.py
    test_models.py
    test_repositories.py
    test_content_blocks.py
    test_previews.py
    test_media.py
```

Keep frontend tests separate under:

```text
tests/frontend/
```

Backend tests should not depend on frontend build output. They should test Flask API behavior and backend services directly.

## Test Categories

### Unit Tests

Unit tests should cover pure or mostly pure backend logic.

Good candidates:

- content block parsing
- generated asset paths
- filename generation
- task numbering logic
- serializer functions
- validation rules
- seed data parsing

These tests should not require a running Flask server.

Example targets:

```text
backend/services/content_blocks.py
backend/services/media.py
backend/repositories.py
```

### Flask Integration Tests

Integration tests should use Flask's `test_client()` and an isolated test database.

Good candidates:

- `GET /api/health`
- `GET /api/tasks`
- `GET /api/tasks/<project_id>/<task_no>`
- `POST /api/preview`
- `POST /api/tasks`
- frontend fallback route behavior

These tests should not run through IIS or FastCGI. IIS behavior is covered by deployment/debug scripts, not the fast backend suite.

### Database Tests

Database tests should use temporary SQLite files or in-memory SQLite.

Use temporary files when behavior depends on filesystem paths, transactions, or SQLite pragmas. Use in-memory SQLite only for very small model tests.

Database tests should cover:

- table creation
- composite primary keys
- foreign key relationships
- cascade delete behavior
- `next_task_no(project_id)`
- duplicate/unique constraint handling
- repository commit rollback behavior

### Media Tests

Media tests should be split into fast and slow layers.

Fast tests:

- path generation
- filename generation
- extension validation
- safe path handling
- fake image/video service calls with monkeypatching

Slow tests:

- real Pillow WebP conversion
- real ffmpeg MP4 conversion

Slow tests should be marked explicitly:

```python
@pytest.mark.slow
```

The default local test command should skip slow tests.

## Recommended Pytest Fixtures

Create `tests/backend/conftest.py` with fixtures like:

```python
import pytest

from backend import create_app
from backend.extensions import db


@pytest.fixture()
def app(tmp_path, monkeypatch):
    database_path = tmp_path / "test.sqlite3"
    asset_root = tmp_path / "assets"
    preview_root = tmp_path / "preview"
    log_root = tmp_path / "logs"

    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("DATABASE_PATH", str(database_path))
    monkeypatch.setenv("ASSET_ROOT", str(asset_root))
    monkeypatch.setenv("PREVIEW_ROOT", str(preview_root))
    monkeypatch.setenv("LOG_ROOT", str(log_root))

    app = create_app()
    app.config.update(TESTING=True)

    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()
```

This gives every test a clean database and temporary runtime folders.

## TDD Workflow By Feature

### Health Endpoint

Start with the simplest backend test:

```python
def test_health_endpoint(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}
```

Then implement only enough route registration to pass.

### Models And Repositories

Write tests around behavior, not implementation details.

Examples:

- Creating a `Project` stores the expected fields.
- Creating the first `Task` for a project gets `task_no == 0`.
- Creating a second task gets `task_no == 1`.
- Deleting a task removes child blocks/text/images/videos.
- Duplicate `Category.name` fails cleanly.

### API Endpoints

For every API endpoint, first write the response contract test.

Example:

```python
def test_tasks_endpoint_returns_task_cards(client, sample_task):
    response = client.get("/api/tasks")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["tasks"][0]["projectId"] == sample_task.project_id
```

The test should define the API shape before frontend code depends on it.

### Loader And Preview

The loader is complex, so test it in layers:

1. Parse form keys into block data.
2. Convert parsed block data into content objects.
3. Save preview files into a temporary preview folder.
4. Create database rows from a submitted form.
5. Expose the behavior through Flask endpoints.

Do not start with a full end-to-end multipart test. Start with the parser.

## Makefile Targets

Recommended backend test targets:

```makefile
test-backend:
	.venv\Scripts\pytest.exe tests/backend -m "not slow"

test-backend-all:
	.venv\Scripts\pytest.exe tests/backend

test:
	$(MAKE) test-backend
```

Later, frontend tests can be added separately:

```makefile
test-frontend:
	cd frontend && npm test
```

## Test Speed Rules

Default backend tests should:

- avoid IIS
- avoid PowerShell deployment scripts
- avoid network calls
- avoid real ffmpeg unless marked slow
- avoid shared production paths
- use `tmp_path`
- avoid sleeping
- avoid relying on test order

If a test needs real files, create them under `tmp_path`.

## Production Safety Tests

Add tests specifically for dangerous behavior:

- reset/seed functions refuse to run unless `APP_ENV == "development"` or `APP_ENV == "testing"`.
- destructive reset also requires an explicit confirmation flag such as `ALLOW_DB_RESET=1`.
- production config never points SQLite into a timestamped release folder.
- asset paths resolve under the configured shared asset root.

These tests prevent CI/CD and server deployment mistakes.

## Initial Test Implementation Plan

1. Add `tests/backend/conftest.py` with isolated app/client/database fixtures.
2. Add `test_api_health.py`.
3. Add `test_app_factory.py` to confirm config, database initialization, and blueprint registration.
4. Add `test_models.py` for table creation and key relationships.
5. Add `test_repositories.py` for `next_task_no`, CRUD, and delete behavior.
6. Add `test_content_blocks.py` for form block parsing and content object creation.
7. Add `test_media.py` with fast path/filename tests and monkeypatched conversion calls.
8. Add slow media conversion tests marked with `@pytest.mark.slow`.
9. Add Makefile targets for backend tests.
10. Run the fast backend suite before every backend feature change.

## Implemented Tests

The current backend suite lives under `tests/backend` and can be run with:

```powershell
make test-backend
```

It currently covers the backend behavior that already exists:

- `conftest.py` creates isolated Flask apps with temporary SQLite databases and temporary runtime folders. This keeps tests away from local development data, IIS, and production paths.
- `test_api_health.py` checks that the `/health` endpoint returns `{"status": "ok"}`.
- `test_app_factory.py` checks app factory configuration, route registration, and the root `app.py` WSGI entrypoint.
- `test_frontend_routes.py` checks how Flask serves the React/Vite build from `frontend/dist`, including fallback behavior when the build is missing.
- `test_models.py` checks table creation, composite task keys, `Task.task_id`, project/task cascading, block child relationships, and the `UserTask` join model.

The suite is intentionally fast and local-only. It does not start IIS, does not run deployment scripts, does not use a real server socket, and does not touch the production SQLite database or shared asset folders.

