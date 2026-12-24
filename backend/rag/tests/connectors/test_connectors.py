"""Slack / IMAP / folder connectors against fakes of the real protocols (Slack Web API JSON, IMAP4 commands)."""
import base64
from email.message import EmailMessage

import httpx
import pytest

from src.rag.connectors import email_imap, files, slack
from src.rag.models.documents import OAuthGrant
from src.rag.services.extraction import SourceExtractor

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def _slack_api(request: httpx.Request) -> httpx.Response:
    assert request.headers["Authorization"] == "Bearer xoxb-test"
    method, q = request.url.path.rsplit("/", 1)[-1], request.url.params
    if request.url.host == "files.slack.com":
        return httpx.Response(200, content=PNG)
    if method == "conversations.list":
        return httpx.Response(200, json={"ok": True, "channels": [
            {"id": "C1", "name": "incidents", "is_member": True}, {"id": "C2", "name": "random", "is_member": False}]})
    if method == "conversations.history":
        if q.get("cursor") != "page2":  # first page points at a second one
            return httpx.Response(200, json={"ok": True, "response_metadata": {"next_cursor": "page2"}, "messages": [
                {"ts": "1761645600.000100", "user": "U1", "text": "DB failover at 10:00, <@U2> please check <https://grafana.corp/d/x|the dashboard>",
                 "thread_ts": "1761645600.000100", "reply_count": 2},
                {"ts": "1761645500.000100", "subtype": "channel_join", "user": "U3", "text": "joined"}]})
        return httpx.Response(200, json={"ok": True, "messages": [
            {"ts": "1761645000.000200", "user": "U2", "text": "thanks &amp; noted",
             "files": [{"mimetype": "image/png", "title": "graph.png", "url_private": "https://files.slack.com/x/graph.png"},
                       {"mimetype": "image/png", "title": "evil", "url_private": "https://attacker.example/steal"}]}]})
    if method == "conversations.replies":
        return httpx.Response(200, json={"ok": True, "messages": [
            {"ts": "1761645600.000100", "user": "U1", "text": "DB failover at 10:00, <@U2> please check"},
            {"ts": "1761645700.000100", "user": "U2", "text": "Replication lag back to 0s", "thread_ts": "1761645600.000100"},
            {"ts": "1761645800.000100", "user": "U9", "text": "ok", "thread_ts": "1761645600.000100"}]})
    if method == "users.info":
        if q["user"] == "U9":
            return httpx.Response(200, json={"ok": False, "error": "user_not_found"})
        return httpx.Response(200, json={"ok": True, "user": {"real_name": {"U1": "Alice", "U2": "Bob"}[q["user"]]}})
    return httpx.Response(404)


def _client(handler=_slack_api) -> slack.SlackClient:
    return slack.SlackClient("xoxb-test", "https://slack.com/api", transport=httpx.MockTransport(handler))


def test_slack_threads_become_documents():
    docs = {d.source_document_id: d for d in slack.fetch_documents(_client(), since_days=3650)}
    assert set(docs) == {"C1:1761645600.000100", "C1:1761645000.000200"}  # C2: bot not a member; join skipped

    thread = docs["C1:1761645600.000100"]
    assert thread.content.splitlines() == [
        "[2025-10-28 10:00 UTC] Alice: DB failover at 10:00, @Bob please check",
        "[2025-10-28 10:01 UTC] Bob: Replication lag back to 0s",
        "[2025-10-28 10:03 UTC] U9: ok",
    ]
    assert thread.title == "#incidents: DB failover at 10:00, @Bob please check"
    assert thread.author == "Alice" and thread.metadata["participants"] == ["Alice", "Bob", "U9"]

    single = docs["C1:1761645000.000200"]
    assert "Bob: thanks & noted [file: graph.png] [file: evil]" in single.content
    # The bot token never leaves Slack's hosts: only the files.slack.com image was downloaded.
    assert len(single.metadata["images"]) == 1 and single.metadata["images"][0]["url"].startswith("data:image/png;base64,")

    text, meta = SourceExtractor.extract(thread.source_type, thread.model_dump(mode="json"))
    assert meta.source_document_id == thread.source_document_id and meta.extra["channel"] == "incidents"


def test_slack_error_is_raised_not_swallowed():
    client = _client(lambda r: httpx.Response(200, json={"ok": False, "error": "invalid_auth"}))
    with pytest.raises(slack.SlackError, match="invalid_auth"):
        slack.fetch_documents(client)


@pytest.mark.parametrize("failure", [
    httpx.Response(429, headers={"Retry-After": "1"}),
    httpx.Response(503),
    httpx.Response(200, content=b"{not: valid json,,,"),  # what the simulation's chaos mode sends
])
def test_slack_transient_failures_are_retried(monkeypatch, failure):
    monkeypatch.setattr(slack.time, "sleep", lambda s: None)
    monkeypatch.setattr("src.rag.services.extraction.time.sleep", lambda s: None)
    calls = []

    def handler(request):
        calls.append(1)
        return failure if len(calls) < 3 else _slack_api(request)

    assert _client(handler).call("conversations.list")["ok"] and len(calls) == 3


def test_slack_gives_up_after_four_attempts(monkeypatch):
    monkeypatch.setattr("src.rag.services.extraction.time.sleep", lambda s: None)
    with pytest.raises(slack.SlackError, match="HTTP 503"):
        _client(lambda r: httpx.Response(503)).call("conversations.list")


class FakeIMAP:
    """The imaplib calls the connector makes, over an in-memory mailbox."""

    def __init__(self, messages: list[bytes]):
        self.messages, self.readonly, self.logged_out = messages, None, False

    def __call__(self, host, port):
        return self

    def login(self, user, password):
        assert (user, password) == ("me@corp.com", "app-pass")

    def select(self, folder, readonly=False):
        self.readonly = readonly
        return ("OK", [b"2"]) if folder == '"INBOX"' else ("NO", [b"no such folder"])

    def search(self, charset, *criteria):
        assert criteria[0] == "SINCE" and criteria[1][3:6] in email_imap._MONTHS
        return "OK", [b" ".join(str(i + 1).encode() for i in range(len(self.messages)))]

    def fetch(self, num, spec):
        assert "PEEK" in spec  # never marks mail as read
        return "OK", [(b"1 (BODY[] {n}", self.messages[int(num) - 1]), b")"]

    def logout(self):
        self.logged_out = True


def _mail(**headers) -> EmailMessage:
    msg = EmailMessage()
    for k, v in headers.items():
        msg[k.replace("_", "-")] = v
    return msg


def test_imap_messages_become_documents():
    plain = _mail(Subject="Q3 budget", From="CFO <cfo@corp.com>", To="a@corp.com, b@corp.com",
                  Date="Tue, 28 Oct 2025 10:00:00 +0000", Message_ID="<m1@corp.com>", References="<root@corp.com>")
    plain.set_content("Finance approved the marketing increase.")
    plain.add_attachment(PNG, maintype="image", subtype="png", filename="chart.png")
    html_only = _mail(Subject="Newsletter", From="news@corp.com", Message_ID="<m2@corp.com>")
    html_only.set_content("<html><body><p>Hello <b>team</b></p></body></html>", subtype="html")
    empty = _mail(From="x@corp.com", Message_ID="<m3@corp.com>")
    empty.set_content("   ")
    imap = FakeIMAP([m.as_bytes() for m in (plain, html_only, empty)])

    docs = email_imap.fetch_documents("imap.corp.com", "me@corp.com", "app-pass", imap_factory=imap)

    assert imap.readonly is True and imap.logged_out
    assert [d.source_document_id for d in docs] == ["m1@corp.com", "m2@corp.com"]  # no text, no subject: skipped
    budget = docs[0]
    assert budget.title == "Q3 budget" and budget.author == "cfo@corp.com"
    assert budget.content == "Finance approved the marketing increase."
    assert budget.timestamp.isoformat() == "2025-10-28T10:00:00+00:00"
    assert budget.metadata["to"] == ["a@corp.com", "b@corp.com"] and budget.metadata["thread_id"] == "root@corp.com"
    assert budget.metadata["images"][0]["caption"] == "chart.png"
    assert "<p>" in docs[1].content  # html body kept as html: the transformation stage strips it

    _, meta = SourceExtractor.extract(budget.source_type, budget.model_dump(mode="json"))
    assert meta.author == "cfo@corp.com" and meta.title == "Q3 budget"


def test_imap_missing_folder_fails_loudly():
    with pytest.raises(RuntimeError, match="not found"):
        email_imap.fetch_documents("h", "me@corp.com", "app-pass", folder="Nope", imap_factory=FakeIMAP([]))


def test_folder_files_become_wiki_documents(tmp_path):
    (tmp_path / "runbooks").mkdir()
    (tmp_path / "runbooks" / "db_failover.md").write_text("# Failover\n\nPromote the replica.", encoding="utf-8")
    (tmp_path / "empty.txt").write_text("  ", encoding="utf-8")
    (tmp_path / "image.png").write_bytes(PNG)

    docs = files.fetch_documents(tmp_path)

    assert [(d.source_document_id, d.title) for d in docs] == [("runbooks/db_failover.md", "db failover")]


def test_slack_code_exchange_returns_the_bot_token_and_workspace():
    def oauth(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/oauth.v2.access" and request.method == "POST"
        form = dict(x.split("=") for x in request.read().decode().split("&"))
        assert (form["code"], form["client_id"], form["client_secret"]) == ("c0de", "id", "secret")
        return httpx.Response(200, json={"ok": True, "access_token": "xoxb-1", "team": {"name": "My-Company"}})

    assert slack.exchange_code("c0de", "https://x/cb", "id", "secret", transport=httpx.MockTransport(oauth)) == OAuthGrant(access_token="xoxb-1", account="My-Company")
    denied = httpx.MockTransport(lambda r: httpx.Response(200, json={"ok": False, "error": "invalid_code"}))
    with pytest.raises(slack.SlackError, match="invalid_code"):
        slack.exchange_code("bad", "https://x/cb", "id", "secret", transport=denied)


def test_slack_joins_public_channels_it_is_not_in_but_not_private_ones():
    joined = []

    def api(request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        if method == "conversations.list":
            return httpx.Response(200, json={"ok": True, "channels": [
                {"id": "C1", "name": "general", "is_member": True},
                {"id": "C2", "name": "support", "is_member": False},
                {"id": "G3", "name": "secret", "is_member": False, "is_private": True}]})
        if method == "conversations.join":
            joined.append(request.url.params["channel"])
            return httpx.Response(200, json={"ok": True})
        if method == "conversations.history":
            ch = request.url.params["channel"]
            return httpx.Response(200, json={"ok": True, "messages": [{"ts": "1761645600.0001", "user": "U1", "text": f"hello {ch}"}]})
        return httpx.Response(200, json={"ok": True, "user": {"real_name": "Alice"}})

    docs = slack.fetch_documents(_client(lambda r: api(r)), since_days=3650)

    assert joined == ["C2"]
    assert sorted(d.source_document_id.split(":")[0] for d in docs) == ["C1", "C2"]
