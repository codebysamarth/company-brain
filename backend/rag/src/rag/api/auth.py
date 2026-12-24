"""Authentication and request payload size limiting middleware (Sprint 5)."""
import hmac

from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from fastapi import HTTPException, Security, status
from fastapi.security.api_key import APIKeyHeader

from src.rag.config.settings import settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_api_key(api_key: str | None = Security(api_key_header)) -> str:
    """Validate X-API-Key against configured API_KEYS list."""
    # Constant-time compare: the search route is reachable from the internet through the tunnel.
    if not api_key or not any(hmac.compare_digest(api_key.encode(), k.encode()) for k in settings.API_KEYS):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API Key",
        )
    return api_key


class PayloadSizeLimitMiddleware:
    """413 for request bodies over the limit (Req 11.5): by Content-Length before reading, and by the bytes actually
    received, since a chunked upload has no Content-Length."""

    def __init__(self, app: ASGIApp, max_payload_bytes: int = settings.MAX_PAYLOAD_SIZE_BYTES):
        self.app = app
        self.max_payload_bytes = max_payload_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        too_large = f"Payload Too Large: maximum request size is {self.max_payload_bytes} bytes."
        length = Headers(scope=scope).get("content-length", "")
        if length.isdigit() and int(length) > self.max_payload_bytes:
            return await PlainTextResponse(too_large, status_code=413)(scope, receive, send)

        received = 0

        async def counted_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.max_payload_bytes:
                # An HTTPException, because FastAPI turns any other error raised while reading the body into a 400.
                raise HTTPException(status_code=413, detail=too_large)
            return message

        await self.app(scope, counted_receive, send)
