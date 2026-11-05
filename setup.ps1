# One-time setup: Python venv + backend deps, frontend deps.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

Write-Host "== Backend: creating venv and installing dependencies" -ForegroundColor Cyan
if (Get-Command uv -ErrorAction SilentlyContinue) {
  uv venv --python 3.11 backend\.venv
  uv pip install --python backend\.venv\Scripts\python.exe -r backend\requirements.txt
} else {
  py -3.11 -m venv backend\.venv
  backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
}
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }

Write-Host "== Frontend: npm install" -ForegroundColor Cyan
npm --prefix frontend install

Write-Host "Done. Run .\start.ps1" -ForegroundColor Green
