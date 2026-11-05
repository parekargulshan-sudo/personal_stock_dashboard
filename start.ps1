# Starts the API (port 8000) and the UI (port 5173) in two windows and opens the browser.
Set-Location $PSScriptRoot
$py = Join-Path $PSScriptRoot 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { Write-Host "Run .\setup.ps1 first" -ForegroundColor Red; exit 1 }

Start-Process -FilePath $py -ArgumentList '-m uvicorn app.main:app --host 127.0.0.1 --port 8000 --app-dir backend' -WorkingDirectory $PSScriptRoot
Start-Process -FilePath 'cmd.exe' -ArgumentList '/k npm --prefix frontend run dev' -WorkingDirectory $PSScriptRoot
Start-Sleep -Seconds 4
Start-Process 'http://localhost:5173'
