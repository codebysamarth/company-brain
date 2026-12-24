"""IMAP mailbox -> one email document per message (Gmail, Outlook, any IMAP server; use an app password).

The folder is opened read-only, so syncing never marks mail as read. Image attachments and inline images travel as
data: URIs in `metadata.images`, where the worker OCRs them like any other image.
"""
import email
import imaplib
from collections.abc import Callable
from datetime import date, timedelta
from email import policy
from email.message import EmailMessage
from email.utils import getaddresses, parsedate_to_datetime

from src.rag.connectors import image_ref
from src.rag.models.api import DocumentSubmissionRequest
from src.rag.models.schemas import SourceType

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def fetch_documents(host: str, user: str, password: str, folder: str = "INBOX", since_days: int = 7, port: int = 993,
                    imap_factory: Callable[[str, int], imaplib.IMAP4] = imaplib.IMAP4_SSL) -> list[DocumentSubmissionRequest]:
    imap = imap_factory(host, port)
    try:
        imap.login(user, password)
        status, _ = imap.select(f'"{folder}"', readonly=True)
        if status != "OK":
            raise RuntimeError(f"IMAP folder {folder!r} not found")
        day = date.today() - timedelta(days=since_days)
        # IMAP dates need English month names; strftime("%b") follows the OS locale.
        _, found = imap.search(None, "SINCE", f"{day.day:02d}-{_MONTHS[day.month - 1]}-{day.year}")
        docs = []
        for num in found[0].split():
            _, parts = imap.fetch(num, "(BODY.PEEK[])")
            raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
            if raw and (doc := message_to_document(raw)):
                docs.append(doc)
        return docs
    finally:
        try:
            imap.logout()
        except (imaplib.IMAP4.error, OSError):
            pass


def message_to_document(raw: bytes) -> DocumentSubmissionRequest | None:
    """One RFC 822 message as a submission; None when it has neither text nor subject."""
    msg: EmailMessage = email.message_from_bytes(raw, policy=policy.default)
    subject = str(msg.get("subject") or "").strip()
    body = msg.get_body(preferencelist=("plain", "html"))
    try:
        text = body.get_content() if body else ""
    except (LookupError, UnicodeError):  # unknown or wrong declared charset
        text = (body.get_payload(decode=True) or b"").decode("utf-8", "replace")
    content = text.strip() or subject
    if not content:
        return None
    images = [
        ref for part in msg.walk()
        if part.get_content_maintype() == "image"
        and (ref := image_ref(part.get_payload(decode=True) or b"", part.get_content_type(), None, part.get_filename()))
    ]
    message_id = str(msg.get("message-id") or "").strip().strip("<>")
    references = str(msg.get("references") or msg.get("in-reply-to") or "").split()
    sender = getaddresses([str(msg.get("from") or "")])
    try:
        sent = parsedate_to_datetime(str(msg["date"])) if msg["date"] else None
    except (TypeError, ValueError):
        sent = None
    if not message_id:  # rare, but the API needs an id: fall back to sender + date + subject
        message_id = f"{sender[0][1] if sender else 'unknown'}|{msg['date']}|{subject}"
    return DocumentSubmissionRequest(
        source_type=SourceType.EMAIL,
        source_document_id=message_id,
        content=content,
        title=subject or None,
        author=(sender[0][1] or sender[0][0]) if sender else None,
        timestamp=sent,
        metadata={
            "to": [addr for _, addr in getaddresses([str(msg.get("to") or "")]) if addr],
            "cc": [addr for _, addr in getaddresses([str(msg.get("cc") or "")]) if addr],
            "thread_id": references[0].strip("<>") if references else message_id,
            "images": images,
        },
    )
