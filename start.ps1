# UptimeSentinel – one-shot local start (Windows PowerShell).
# Creates the virtualenv, installs dependencies, builds the dashboard and runs the API on port 8020.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv")) {
    python -m venv .venv
}
& .\.venv\Scripts\python -m pip install --quiet -r backend\requirements-dev.txt

Push-Location frontend
if (-not (Test-Path "node_modules")) { npm install }
npm run build
Pop-Location

Write-Host "UptimeSentinel: dashboard http://localhost:8020  ·  API docs http://localhost:8020/docs"
& .\.venv\Scripts\uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8020
