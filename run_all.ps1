<#
.SYNOPSIS
    Unified launcher for Company Brain (RAG + Celery, Orchestrator, Gateway Backend, Frontend).
.DESCRIPTION
    Starts all 5 application processes in separate PowerShell windows.
    Prerequisites: PostgreSQL (5432), Redis (6379), and Qdrant (6333) must already be running.
#>

$Root = $PSScriptRoot

function Resolve-Python($preferred, $fallback) {
    if (Test-Path $preferred) { return $preferred }
    if (Test-Path $fallback) { return $fallback }
    return "python"
}

$PyRag = Resolve-Python "$Root\backend\rag\.venv\Scripts\python.exe" "D:\venvs\team1a\Scripts\python.exe"
$PyOrch = Resolve-Python "$Root\backend\orchestrator\.venv\Scripts\python.exe" "D:\venvs\team1b\Scripts\python.exe"
$PyGateway = Resolve-Python "$Root\backend\.venv\Scripts\python.exe" "D:\venvs\team1c\Scripts\python.exe"

Write-Host "Starting Company Brain unified services..." -ForegroundColor Cyan

# 1. RAG Search & Ingestion API (Port 8001)
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\backend\rag'; `$env:PYTHONPATH='$Root\backend\rag\src'; & '$PyRag' -m uvicorn rag.api.app:app --host 127.0.0.1 --port 8001"

# 2. RAG Celery Worker
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\backend\rag'; `$env:PYTHONPATH='$Root\backend\rag\src'; & '$PyRag' -m celery -A rag.workers.celery_app worker -Q high_priority,default,low_priority --pool=solo"

# 3. Multi-Agent Orchestrator (Port 8002)
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\backend\orchestrator'; `$env:PYTHONPATH='$Root\backend\orchestrator\src'; & '$PyOrch' -m uvicorn orchestrator.app:app --host 127.0.0.1 --port 8002"

# 4. Auth, RBAC & Governance FastAPI Gateway (Port 8000)
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root'; & '$PyGateway' -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000"

# 5. React / TypeScript Frontend (Port 5173)
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\frontend'; npm run dev -- --host 127.0.0.1 --port 5173"

Write-Host "All 5 service windows launched! Open http://127.0.0.1:5173 once startup completes." -ForegroundColor Green
