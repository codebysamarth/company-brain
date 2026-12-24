"""Webhook subscriber management (Req 8.2). Delivery itself lives in services/webhook_service.py."""
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from src.rag.api.auth import verify_api_key
from src.rag.db.session import get_db
from src.rag.models.api import WebhookRegistrationRequest, WebhookRegistrationResponse
from src.rag.services import webhook_service

router = APIRouter(prefix="/api/v1/webhooks", tags=["Webhooks"], dependencies=[Depends(verify_api_key)])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=WebhookRegistrationResponse,
             summary="Register a webhook subscriber")
def register_webhook(request: WebhookRegistrationRequest, db: Session = Depends(get_db)) -> WebhookRegistrationResponse:
    """Payloads are signed with `secret` (X-Webhook-Signature: hex HMAC-SHA256 of the body)."""
    return webhook_service.to_response(webhook_service.register(db, request))


@router.get("", response_model=list[WebhookRegistrationResponse], summary="List webhook subscribers")
def list_webhooks(db: Session = Depends(get_db)) -> list[WebhookRegistrationResponse]:
    return [webhook_service.to_response(s) for s in webhook_service.list_subscribers(db)]


@router.delete("/{subscriber_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Remove a webhook subscriber")
def delete_webhook(subscriber_id: str, db: Session = Depends(get_db)) -> Response:
    if not webhook_service.unregister(db, subscriber_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Webhook {subscriber_id} not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
