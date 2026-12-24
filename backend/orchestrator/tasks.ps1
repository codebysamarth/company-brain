# Windows helper (no `make` required). Usage:  .\tasks.ps1 <target>
# Targets: install | redis | migrate | test | run | serve | tunnel | demo | smoke
param([Parameter(Position = 0)][string]$Target = "help")

switch ($Target) {
    "install" { python -m pip install -e ".[dev]" }
    "redis"   {
        $bin  = "$env:LOCALAPPDATA\Memurai\Memurai"
        $data = "$env:LOCALAPPDATA\Memurai\data"
        if (Get-Process memurai -ErrorAction SilentlyContinue) { Write-Host "Redis already running on 6379" }
        else {
            New-Item -ItemType Directory -Force -Path $data | Out-Null
            Start-Process -FilePath "$bin\memurai.exe" -ArgumentList "--port 6379 --dir `"$data`" --save 900 1" -WindowStyle Hidden
            Write-Host "Started Redis on port 6379"
        }
    }
    "migrate" { alembic upgrade head }
    "test"    { pytest }
    "run"     { uvicorn orchestrator.app:app --reload }
    "serve"   { uvicorn orchestrator.app:app --host 127.0.0.1 --port 8000 }
    "tunnel"  { cloudflared tunnel --url http://localhost:8000 }
    "demo"    { python scripts/demo.py }
    "smoke"   { python scripts/smoke.py }
    default   { Write-Host "Targets: install | redis | migrate | test | run | serve | tunnel | demo | smoke" }
}
