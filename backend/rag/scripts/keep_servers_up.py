"""Keep the local stack and team 1-B's public search up: checks every minute, restarts what is down.

    .venv/Scripts/python.exe scripts/keep_servers_up.py          # runs until stopped; log: logs/watchdog.log
    .venv/Scripts/python.exe scripts/keep_servers_up.py --once   # one check and repair, then exit

Watches the Docker containers (Postgres, Qdrant, Redis), the API on :8010, one Celery worker, Celery beat, and
`serve_public.py` (public_app :8100 + Cloudflare tunnel), the last both on this PC and through its public URL.
Servers already running are kept; only a dead one is started again. A quick tunnel gets a NEW URL when it restarts:
it is written to .secrets/public_url.txt and logged as "NEW SEARCH_API_URL", and team 1-B needs it.
"""
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "logs"
URL_FILE = ROOT / ".secrets" / "public_url.txt"
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
CELERY = str(ROOT / ".venv" / "Scripts" / "celery.exe")
CONTAINERS = ("rag-postgres", "rag-qdrant", "rag-redis-6380")
API_PORT = 8010
TUNNEL_FAILS_BEFORE_RESTART = 3  # a quick tunnel blips now and then; a restart changes team 1-B's URL
# Started detached and without a console, so they outlive this watchdog and never pop up a window.
_DETACHED = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW

START = {
    "api": [PY, "-m", "uvicorn", "src.rag.api.app:app", "--host", "127.0.0.1", "--port", str(API_PORT)],
    "worker": [CELERY, "-A", "src.rag.workers.celery_app", "worker", "-l", "INFO",
               "-Q", "high_priority,default,low_priority", "-P", "solo"],
    "beat": [CELERY, "-A", "src.rag.workers.celery_app", "beat", "-l", "INFO"],
    "public": [PY, "-u", "scripts/serve_public.py"],
}
# How each server shows up in a process command line (to tell it is running, and to clear a half-dead one).
MATCH = {"worker": ("src.rag.workers.celery_app", " worker"), "beat": ("src.rag.workers.celery_app", " beat"),
         "public": ("serve_public.py",), "public_app": ("src.rag.api.public_app:app",), "cloudflared": ("cloudflared", "127.0.0.1:8100")}


def log(msg: str) -> None:
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    with open(LOGS / "watchdog.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")


def ok(url: str) -> bool:
    try:
        return httpx.get(url, timeout=10).status_code == 200
    except httpx.HTTPError:
        return False


def command_lines() -> list[str]:
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }"],
                         capture_output=True, text=True).stdout
    return [l for l in out.splitlines() if "keep_servers_up" not in l and "Get-CimInstance" not in l]


def pids(lines: list[str], name: str) -> list[int]:
    return [int(l.split("\t")[0]) for l in lines if "\t" in l and all(m in l for m in MATCH[name])]


def start(name: str) -> None:
    with open(LOGS / f"{name}.log", "a", encoding="utf-8") as out:
        subprocess.Popen(START[name], cwd=ROOT, stdout=out, stderr=subprocess.STDOUT, creationflags=_DETACHED)
    log(f"STARTED {name}")


def kill(pid_list: list[int]) -> None:
    for pid in pid_list:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)


def public_url() -> str:
    return URL_FILE.read_text().strip().removesuffix("/api/v1") if URL_FILE.exists() else ""


def check(state: dict) -> None:
    running = subprocess.run(["docker", "ps", "--format", "{{.Names}}"], capture_output=True, text=True).stdout.split()
    if down := [c for c in CONTAINERS if c not in running]:
        log(f"DOWN containers {down}")
        subprocess.run(["docker", "start", *down], capture_output=True)
        time.sleep(15)  # Postgres and Qdrant health before the servers that need them

    if not ok(f"http://127.0.0.1:{API_PORT}/health"):
        time.sleep(5)  # one retry: the API answers slowly while it loads models
        if not ok(f"http://127.0.0.1:{API_PORT}/health"):
            log("DOWN api")
            start("api")

    lines = command_lines()
    for name in ("worker", "beat"):
        if not pids(lines, name):
            log(f"DOWN {name}")
            start(name)

    url = public_url()
    local_ok = ok("http://127.0.0.1:8100/health")
    remote_ok = local_ok and bool(url) and ok(url + "/health")
    state["tunnel_fails"] = 0 if remote_ok else state.get("tunnel_fails", 0) + 1
    # judged by what team 1-B sees, not by serve_public.py itself: its two children keep serving if only it dies
    if not local_ok or state["tunnel_fails"] >= TUNNEL_FAILS_BEFORE_RESTART:
        log(f"DOWN public (local: {local_ok}, url {url}: {remote_ok})")
        kill(pids(lines, "public") + pids(lines, "public_app") + pids(lines, "cloudflared"))
        time.sleep(3)
        start("public")
        for _ in range(60):  # serve_public writes the URL file after its self-check passes
            time.sleep(5)
            if public_url() != url and ok(public_url() + "/health"):
                break
        new = public_url()
        log(f"NEW SEARCH_API_URL = {new}/api/v1" if new != url else f"public restarted, URL unchanged: {new}/api/v1")
        state["tunnel_fails"] = 0
    elif not remote_ok:
        log(f"public URL not answering ({state['tunnel_fails']}/{TUNNEL_FAILS_BEFORE_RESTART} before a restart)")


def main() -> None:
    LOGS.mkdir(exist_ok=True)
    state: dict = {}
    if "--once" in sys.argv:
        check(state)
        return
    log(f"watchdog started (pid {os.getpid()}), public URL {public_url()}/api/v1")
    last_beat = 0.0
    while True:
        try:
            check(state)
        except Exception as exc:  # the watchdog itself must not die on one bad check
            log(f"check failed: {exc!r}")
        if time.time() - last_beat > 3600:
            log("all up" if not state.get("tunnel_fails") else "running, public URL flaky")
            last_beat = time.time()
        time.sleep(60)


if __name__ == "__main__":
    main()
