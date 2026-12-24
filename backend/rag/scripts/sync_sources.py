"""Pull real sources and submit them to the ingestion API now. Idempotent: unchanged items come back as duplicates.
The worker also runs this every SOURCE_SYNC_INTERVAL_HOURS (src/rag/connectors/sync.py).

    .venv/Scripts/python.exe scripts/sync_sources.py --slack --notion --jira --email --files docs_folder --since-days 7

Sources: every manager's connected apps (their onboarding links), plus the company .env credentials SLACK_BOT_TOKEN
(+ SLACK_CHANNELS) and IMAP_HOST/IMAP_USER/IMAP_PASSWORD. --email covers Gmail and IMAP. The API key is INGEST_API_KEY
(default: default-dev-key).
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.rag.connectors import files, sync  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--since-days", type=int, default=7)
    parser.add_argument("--slack", action="store_true")
    parser.add_argument("--notion", action="store_true")
    parser.add_argument("--jira", action="store_true")
    parser.add_argument("--email", action="store_true")
    parser.add_argument("--files", type=Path, help="folder of .md/.txt/.html files, ingested as wiki pages")
    args = parser.parse_args()
    key = os.environ.get("INGEST_API_KEY", "default-dev-key")

    providers = {p for flag, names in (("slack", ["slack"]), ("notion", ["notion"]), ("jira", ["jira"]),
                                       ("email", ["gmail", "email"])) if getattr(args, flag) for p in names}
    if not providers and not args.files:
        sys.exit("nothing to sync: pass --slack, --notion, --jira, --email and/or --files <folder>")
    if providers:
        report = sync.sync(args.api, key, args.since_days, providers=providers)
        for name, result in report.items():
            print(f"{name}: {result}")
        if not report:
            print("none of the chosen sources is connected (manager links) or set in .env")
    if args.files:
        docs = files.fetch_documents(args.files)
        print(f"files: {len(docs)} documents -> {dict(sync.submit(args.api, key, docs))}")


if __name__ == "__main__":
    main()
