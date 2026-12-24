"""One command to expose search to team 1-B: public_app on 127.0.0.1:8100 + a Cloudflare tunnel, self-checked.

    .venv/Scripts/python.exe scripts/serve_public.py            # start (reuses the saved key)
    .venv/Scripts/python.exe scripts/serve_public.py --rotate   # new key first (the old one stops working)

Key: TEAM_1B_API_KEY env, else `.secrets/team1b.key` (git-ignored), else a new one is generated and saved there.
The public app runs with that key only, so the dev keys (default-dev-key) are refused through the tunnel.
Tunnel: CLOUDFLARE_TUNNEL_TOKEN + PUBLIC_URL env -> named tunnel (stable hostname, needs a Cloudflare account and
domain); otherwise a quick tunnel (https://<words>.trycloudflare.com, no account, a new URL on every start).
Needs Qdrant running; Postgres, Redis and the main API are not used by search. Ctrl+C stops both processes.
"""
import argparse
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
SECRETS = ROOT / ".secrets"
KEY_FILE = SECRETS / "team1b.key"
URL_FILE = SECRETS / "public_url.txt"
PORT = 8100
LOCAL = f"http://127.0.0.1:{PORT}"
_QUICK_URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def team_key(rotate: bool) -> str:
    if (key := os.environ.get("TEAM_1B_API_KEY")) and not rotate:
        return key
    if KEY_FILE.exists() and not rotate:
        return KEY_FILE.read_text().strip()
    SECRETS.mkdir(exist_ok=True)
    key = secrets.token_urlsafe(32)
    KEY_FILE.write_text(key)
    return key


def cloudflared() -> str:
    found = shutil.which("cloudflared")
    for candidate in (found, r"C:\Program Files (x86)\cloudflared\cloudflared.exe", r"C:\Program Files\cloudflared\cloudflared.exe"):
        if candidate and Path(candidate).exists():
            return candidate
    sys.exit("cloudflared not found: winget install --id Cloudflare.cloudflared (or see developers.cloudflare.com)")


def wait_until(url: str, seconds: float, expect: int = 200) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            if httpx.get(url, timeout=5).status_code == expect:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(1)
    return False


def start_tunnel(exe: str) -> tuple[subprocess.Popen, str]:
    """The tunnel process and its public base URL."""
    if token := os.environ.get("CLOUDFLARE_TUNNEL_TOKEN"):
        if not (url := os.environ.get("PUBLIC_URL")):
            sys.exit("CLOUDFLARE_TUNNEL_TOKEN needs PUBLIC_URL too (the hostname routed to http://127.0.0.1:8100)")
        # Token via env, not argv, so it does not show in process listings.
        proc = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "run"], env={**os.environ, "TUNNEL_TOKEN": token},
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return proc, url.rstrip("/")
    proc = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "--url", LOCAL],
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    found: list[str] = []

    def read() -> None:  # keep draining stderr after the URL, or cloudflared blocks on a full pipe
        for line in proc.stderr:
            if not found and (m := _QUICK_URL.search(line)):
                found.append(m.group(0))

    threading.Thread(target=read, daemon=True).start()
    deadline = time.time() + 60
    while not found and time.time() < deadline and proc.poll() is None:
        time.sleep(0.5)
    if not found:
        proc.terminate()
        sys.exit("cloudflared printed no trycloudflare.com URL within 60 s (network or Cloudflare rate limit?)")
    return proc, found[0]


def self_check(base: str, key: str) -> list[str]:
    """What team 1-B will see: health and search work with the key; nothing else is reachable."""
    c = httpx.Client(base_url=base, timeout=30)
    body = {"query": "test", "top_k": 1}
    checks = {
        "GET /health -> 200": c.get("/health").status_code == 200,
        "search with key -> 200": c.post("/api/v1/search", json=body, headers={"X-API-Key": key}).status_code == 200,
        "search without key -> 401": c.post("/api/v1/search", json=body).status_code == 401,
        "search with dev key -> 401": c.post("/api/v1/search", json=body, headers={"X-API-Key": "default-dev-key"}).status_code == 401,
        "ingestion not exposed -> 404": c.post("/api/v1/documents", json={}, headers={"X-API-Key": key}).status_code == 404,
        "visualizer not exposed -> 404": c.get("/api/v1/visualize/stats").status_code == 404,
        "docs not exposed -> 404": c.get("/docs").status_code == 404,
    }
    return [f"{'PASS' if ok else 'FAIL'} {name}" for name, ok in checks.items()]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rotate", action="store_true", help="generate a new team key (the old one stops working)")
    args = parser.parse_args()

    key = team_key(args.rotate)
    exe = cloudflared()
    try:
        httpx.get(LOCAL + "/health", timeout=2)
        sys.exit(f"port {PORT} is already in use: stop the other server first")
    except httpx.HTTPError:
        pass

    env = {**os.environ, "API_KEYS": f'["{key}"]'}
    api = subprocess.Popen([sys.executable, "-m", "uvicorn", "src.rag.api.public_app:app", "--host", "127.0.0.1",
                            "--port", str(PORT), "--log-level", "warning",
                            "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1"], cwd=ROOT, env=env)
    tunnel = None
    try:
        if not wait_until(LOCAL + "/health", 120):
            sys.exit("public_app did not answer /health within 120 s")
        tunnel, base = start_tunnel(exe)
        print(f"tunnel up, waiting for {base} to resolve ...", flush=True)
        if not wait_until(base + "/health", 90):
            sys.exit(f"{base}/health unreachable after 90 s")
        report = self_check(base, key)
        SECRETS.mkdir(exist_ok=True)
        URL_FILE.write_text(base + "/api/v1\n")
        print("\n".join(report))
        print(f"\nSEARCH_API_URL = {base}/api/v1")
        print(f"Manager links  = set PUBLIC_BASE_URL={base} in .env, then create them in the dashboard")
        print(f"X-API-Key      = {key}   (also in {KEY_FILE.relative_to(ROOT)}; send it separately from the URL)")
        print("Ctrl+C stops the tunnel and the API.", flush=True)
        while api.poll() is None and tunnel.poll() is None:
            time.sleep(1)
        print("a process exited: " + ("public_app" if api.poll() is not None else "cloudflared"))
    except KeyboardInterrupt:
        pass
    finally:
        for proc in (tunnel, api):
            if proc and proc.poll() is None:
                proc.terminate()


if __name__ == "__main__":
    main()
