"""Run the real API or worker with the provider hosts (slack.com, api.notion.com, Google, Atlassian) routed to the local
fake providers (scripts/fake_providers.py). Test only: nothing in src/ changes; only the network is re-pointed.

    .venv/Scripts/python.exe scripts/run_with_fake_providers.py api 8011
    .venv/Scripts/python.exe scripts/run_with_fake_providers.py worker
    .venv/Scripts/python.exe scripts/run_with_fake_providers.py public 8101   # public_app, behind proxy headers

Server-side calls go through an httpx transport that rewrites those hosts; the consent-page redirect the browser
follows is rewritten the same way. .env Slack/IMAP credentials are blanked so no real token reaches the fakes.
"""
import os
import sys
from pathlib import Path

FAKE = os.environ.get("FAKE_PROVIDERS_URL", "http://127.0.0.1:8900")
API_PORT = sys.argv[2] if len(sys.argv) > 2 else "8011"
os.environ.update({
    # public: like the tunnel, the address comes from the forwarded headers, not from settings
    "PUBLIC_BASE_URL": "" if sys.argv[1] == "public" else os.environ.get("PUBLIC_BASE_URL", f"http://127.0.0.1:{API_PORT}"),
    "SOURCE_SYNC_API_URL": f"http://127.0.0.1:{API_PORT}",
    "SLACK_BOT_TOKEN": "", "IMAP_HOST": "", "IMAP_USER": "", "IMAP_PASSWORD": "",
    **{f"{p.upper()}_CLIENT_ID": f"fake-{p}-client" for p in ("slack", "notion", "gmail", "jira")},
    **{f"{p.upper()}_CLIENT_SECRET": os.environ.get(f"FAKE_{p.upper()}_SECRET", f"fake-{p}-secret")
       for p in ("slack", "notion", "gmail", "jira")},
})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402

HOSTS = {"slack.com": "/slack", "api.notion.com": "/notion", "accounts.google.com": "/google-accounts",
         "oauth2.googleapis.com": "/google-oauth", "gmail.googleapis.com": "/gmail",
         "auth.atlassian.com": "/atl-auth", "api.atlassian.com": "/atl-api"}


def _reroute(url: httpx.URL) -> httpx.URL:
    prefix = HOSTS.get(url.host)
    return httpx.URL(FAKE + prefix + url.raw_path.decode()) if prefix else url


class _Rerouting(httpx.HTTPTransport):
    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host in HOSTS:
            request.url = _reroute(request.url)
            request.headers["Host"] = request.url.netloc.decode()
        return super().handle_request(request)


_client_init = httpx.Client.__init__


def _init(self, *args, transport=None, **kwargs):
    _client_init(self, *args, transport=transport or _Rerouting(), **kwargs)


httpx.Client.__init__ = _init

from src.rag.connectors import gmail, jira, notion, slack  # noqa: E402

for _module in (slack, notion, gmail, jira):
    _module.authorize_url = (lambda original: lambda *a: str(_reroute(httpx.URL(original(*a)))))(_module.authorize_url)

if __name__ == "__main__":
    if sys.argv[1] == "api":
        import uvicorn
        uvicorn.run("src.rag.api.app:app", host="127.0.0.1", port=int(API_PORT), log_level="warning")
    elif sys.argv[1] == "public":
        import uvicorn
        uvicorn.run("src.rag.api.public_app:app", host="127.0.0.1", port=int(API_PORT), log_level="warning",
                    proxy_headers=True, forwarded_allow_ips="127.0.0.1")
    else:
        from src.rag.workers.celery_app import celery_app
        import src.rag.workers.tasks  # noqa: F401  (registers the tasks, as -A does)
        celery_app.worker_main(["worker", "-l", "INFO", "-Q", "high_priority,default,low_priority", "-P", "solo"])
