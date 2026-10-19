[CmdletBinding()]
param([switch]$Reconcile)
$ErrorActionPreference = 'Stop'
$appRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$shared = Join-Path $appRoot 'shared'
$configPath = Join-Path $shared 'config\rag-worker.json'
$config = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
if ($config.RAG_ENVIRONMENT -ne 'production' -or $config.RAG_INDEX_WRITER_ENABLED -ne 'true') {
    throw 'This entry point requires explicit production writer configuration.'
}
# This protected configuration belongs to the worker, never the IIS app pool.
foreach ($name in @('AZURE_SEARCH_ENDPOINT', 'AZURE_SEARCH_INDEX', 'AZURE_SEARCH_API_KEY', 'AZURE_ALLOWED_GEOGRAPHY')) {
    if (-not $config.$name) { throw ('Missing worker configuration: ' + $name) }
    [Environment]::SetEnvironmentVariable($name, [string]$config.$name, 'Process')
}
$env:APP_ENV = 'production'
$env:RAG_ENVIRONMENT = 'production'
$env:RAG_INDEX_WRITER_ENABLED = 'true'
$env:RAG_AZURE_ENABLED = 'true'
$env:RAG_GENERATION_ENABLED = 'false'
$env:RAG_DISABLE_RAW_CONTENT_LOGGING = 'true'
$env:RAG_REQUIRE_PRIVATE_NETWORK = 'false'
$env:AZURE_AUTH_MODE = 'api_key'
$env:AZURE_OPENAI_ENDPOINT = ''
$env:AZURE_OPENAI_EMBEDDING_DEPLOYMENT = ''
$env:AZURE_OPENAI_CHAT_DEPLOYMENT = ''
$env:DATABASE_PATH = Join-Path $shared 'data\design-atlas.sqlite3'
$env:ASSET_ROOT = Join-Path $shared 'assets'
$env:LOG_ROOT = Join-Path $shared 'logs'
if (-not (Test-Path -LiteralPath $env:DATABASE_PATH)) { throw 'Production database not found.' }
$python = Join-Path (Split-Path $PSScriptRoot -Parent) '.venv\Scripts\python.exe'
$arguments = @((Join-Path $PSScriptRoot 'rag_sync.py'), '--once')
if ($Reconcile) { $arguments += '--reconcile' }
& $python @arguments
exit $LASTEXITCODE
