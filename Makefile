# development
setup-be-env:
	@echo "Setting up the back-end environment..."
	cd scripts && powershell -ExecutionPolicy Bypass -File setup_uv.ps1 -IncludeDevDependencies

setup-fe-env:
	@echo "Setting up the front-end environment..."
	cd scripts && powershell -ExecutionPolicy Bypass -File setup_vite.ps1

setup-env:

	@echo "Setting up back-end and front-end environments..."
	cd scripts && powershell -ExecutionPolicy Bypass -File setup_uv.ps1 -IncludeDevDependencies
	cd scripts && powershell -ExecutionPolicy Bypass -File setup_vite.ps1

update-be-env:
	@echo "Looking for new dependencies and updating Python environment."
	powershell -Command "uv lock" 
	powershell -Command "uv sync"

# Database migrations. Create revisions with ARGS="-m \"message\"".
# Local/dev commands use the configured local DATABASE_PATH or local.sqlite3 by default.
db-history-local:
	@echo Showing database migration history...
	uv run flask --app app db history

db-current-local:
	@echo Showing current local development database migration revision...
	powershell -Command "$$env:APP_ENV='development'; uv run flask --app app db current"

db-upgrade-local:
	@echo Applying migrations to local development database...
	powershell -Command "$$env:APP_ENV='development'; uv run flask --app app db upgrade"

db-migrate:
	@echo Generating a new database migration from model changes...
	powershell -Command "$$env:APP_ENV='development'; uv run flask --app app db migrate $(ARGS)"

seed-db-simple:
	@echo "Seeding database with sample projects..."
	powershell -Command "$$env:APP_ENV='development'; .venv\Scripts\python.exe -m devtools.seeds"

seed-db:
	@echo "Seeding local development database..."
	powershell -Command "$$env:APP_ENV='development'; .venv\Scripts\python.exe -m devtools.db_populate.run_loader_web"

# Manual production-only single pass; requires explicit writer configuration.
# Automatic operation is nightly via register-rag-prod; frequency changes require user approval.
# Pass ARGS="--once --reconcile" for a single reconciliation pass.
rag-sync:
	.venv\Scripts\python.exe scripts/rag_sync.py $(ARGS)

# local runner for both backend and frontend
run:
	@echo "LAUNCHING FULL APPLICATION LOCALLY..."
	@echo "This process will open two terminals - One for the backend and one for the frontend."
	cd scripts && powershell -ExecutionPolicy Bypass -File run_local.ps1

# local runner for backend only
be:
	@echo "LAUNCHING BACKEND..."
	cd scripts && powershell -ExecutionPolicy Bypass -File run_backend_local.ps1

# local runner for frontend only
fe:
	@echo "LAUNCHING FRONTEND..."
	cd scripts && powershell -ExecutionPolicy Bypass -File run_frontend_local.ps1

# test runner
test-backend:
	@echo "Running backend tests..."
	uv run --with pytest pytest tests/backend

test-scripts:
	@echo "Running scripts tests..."
	uv run --with pytest pytest tests/scripts

test-loader-form:
	@echo "Running loader form frontend tests..."
	cd frontend && npm run test -- src/api/loader.test.ts src/pages/LoaderPage.test.tsx
	@echo "Running loader form browser smoke test..."
	cd frontend && npm run test:e2e -- tests/e2e/loader.spec.ts
	@echo "Running loader backend API tests..."
	uv run --with pytest pytest tests/backend/test_loader_api.py --basetemp .uv-tmp/pytest-loader

test:
	$(MAKE) test-backend
	$(MAKE) test-scripts

# Debugging
server-debug:

	@echo "Starting server debugger..."
	cd scripts/debugging && powershell -ExecutionPolicy Bypass -File debug_flask_iis.ps1

# CI/CD 

# Sequential deployment: a failed dev deployment prevents production deployment.
.PHONY: deploy-all deploy-dev deploy-prod
deploy-all:
	$(MAKE) deploy-dev
	$(MAKE) deploy-prod

# Development
deploy-dev:

	@echo "Building frontend..."
	cd scripts && powershell -ExecutionPolicy Bypass -File build_vite.ps1 -SkipSetup

	@echo "Deploying on server..."
	cd scripts && powershell -ExecutionPolicy Bypass -File remote_install.ps1 -Environment development

# when deploying with seeded content, application pool must be manually started on the server
deploy-dev-seed:

	@echo "Building frontend..."
	cd scripts && powershell -ExecutionPolicy Bypass -File build_vite.ps1 -SkipSetup

	@echo "Deploying on server with seeded shared content..."
	cd scripts && powershell -ExecutionPolicy Bypass -File remote_install.ps1 -Environment development -DeploySeed

rollback-dev:
	@echo "Rolling back to the previous version on the server..."
	cd scripts && powershell -ExecutionPolicy Bypass -File remote_rollback.ps1 -Environment development

register-backup-dev:
	@echo Registering development shared backup scheduled task...
	cd scripts && powershell -ExecutionPolicy Bypass -File register_backup_task.ps1 -Environment development

db-admin-dev:
	@echo Launching development database admin CLI...
	cd scripts && powershell -ExecutionPolicy Bypass -File db_admin.ps1 -Environment development $(ARGS)

# Sync local workstation user rows from local backend/team.json into local.sqlite3.
# Default is a dry-run; pass ARGS="--apply" to insert missing users and update changed portraits.
sync-team-local:
	@echo Syncing local user table from local backend/team.json...
	cd scripts && powershell -ExecutionPolicy Bypass -File sync_team_users.ps1 -Environment local $(ARGS)

# Sync development server user rows from the deployed design-atlas-dev current/backend/team.json.
# Default is a dry-run; pass ARGS="--apply" to insert missing users and update changed portraits.
# Extra database users are reported and left untouched.
# Always deploy latest version before running this command.
sync-team-dev:
	@echo Syncing development server user table from deployed backend/team.json...
	cd scripts && powershell -ExecutionPolicy Bypass -File sync_team_users.ps1 -Environment development $(ARGS)

# Production
deploy-prod:

	@echo "Building frontend..."
	cd scripts && powershell -ExecutionPolicy Bypass -File build_vite.ps1 -SkipSetup

	@echo "Deploying on server..."
	cd scripts && powershell -ExecutionPolicy Bypass -File remote_install.ps1 -Environment production

# when deploying with seeded content, application pool must be manually started on the server
deploy-prod-seed:

	@echo "Building frontend..."
	cd scripts && powershell -ExecutionPolicy Bypass -File build_vite.ps1 -SkipSetup

	@echo "Deploying on server with seeded shared content..."
	cd scripts && powershell -ExecutionPolicy Bypass -File remote_install.ps1 -Environment production -DeploySeed

rollback-prod:
	@echo "Rolling back to the previous version on the server..."
	cd scripts && powershell -ExecutionPolicy Bypass -File remote_rollback.ps1 -Environment production

register-backup-prod:
	@echo Registering production shared backup scheduled task...
	cd scripts && powershell -ExecutionPolicy Bypass -File register_backup_task.ps1 -Environment production

db-admin-prod:
	@echo Launching production database admin CLI...
	cd scripts && powershell -ExecutionPolicy Bypass -File db_admin.ps1 -Environment production $(ARGS)

# Read-only production schema check: prints the database's current Alembic revision
# and the latest migration head available in the deployed production code.
db-status-prod:
	@echo Checking production database migration status...
	cd scripts && powershell -ExecutionPolicy Bypass -File db_migration_status.ps1 -Environment production $(ARGS)

# Sync production user rows from the deployed design-atlas current/backend/team.json.
# Default is a dry-run; pass ARGS="--apply" to apply changes after creating a production backup.
# Optional forwarding examples: ARGS="--apply", ARGS="-TargetFolder design-atlas --apply".
# Always deploy latest version before running this command.
sync-team-prod:
	@echo Syncing production user table from deployed backend/team.json...
	cd scripts && powershell -ExecutionPolicy Bypass -File sync_team_users.ps1 -Environment production $(ARGS)


# Copy the production RAG Tester; configure devtools/rag-tester.local.json first.
sync-rag-tester-local:
	powershell -NoProfile -ExecutionPolicy Bypass -File scripts/sync_rag_tester.ps1 -Environment local $(ARGS)

sync-rag-tester-dev:
	powershell -NoProfile -ExecutionPolicy Bypass -File scripts/sync_rag_tester.ps1 -Environment development $(ARGS)

# Register only; does not immediately run indexing or reconcile the index.
register-rag-prod:
	powershell -NoProfile -ExecutionPolicy Bypass -File scripts/register_rag_task.ps1 $(ARGS)
