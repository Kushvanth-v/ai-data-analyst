$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Building frontend bundle..." -ForegroundColor Cyan
Push-Location "$Root\frontend"
npm.cmd run build
Pop-Location

Write-Host "Starting DataMind AI FastAPI server on http://127.0.0.1:8000 ..." -ForegroundColor Green
Push-Location "$Root\backend"
& "$Root\.venv\Scripts\uvicorn.exe" app.main:app --host 127.0.0.1 --port 8000
Pop-Location
