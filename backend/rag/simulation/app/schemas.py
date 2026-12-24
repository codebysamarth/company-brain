"""
Pydantic schemas.

`DocumentSubmissionRequest` is a byte-for-byte mirror of the schema defined
in the Team 1a design doc (Requirement 11 / "Ingestion Endpoints" section):

    class DocumentSubmissionRequest(BaseModel):
        content: str
        source_type: SourceType
        metadata: dict
        source_document_id: str
        title: Optional[str] = None
        author: Optional[str] = None
        timestamp: Optional[datetime] = None

Keeping it identical means the objects returned by GET /bridge/pending can
be POSTed to the real Ingestion_Service's `/api/v1/documents` with no
translation step.
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class SourceType(str, Enum):
    EMAIL = "email"
    MESSAGING = "messaging"
    TICKETING = "ticketing"


class ImageReference(BaseModel):
    url: str
    alt_text: Optional[str] = None
    caption: Optional[str] = None
    surrounding_context: Optional[str] = None


class DocumentSubmissionRequest(BaseModel):
    content: str
    source_type: SourceType
    metadata: dict
    source_document_id: str
    title: Optional[str] = None
    author: Optional[str] = None
    timestamp: Optional[datetime] = None


class GenerateRequest(BaseModel):
    count: int = Field(default=5, ge=1, le=200)
    include_images: Optional[bool] = None  # override the source's image_probability for this call


class SourceConfigUpdate(BaseModel):
    enabled: Optional[bool] = None
    interval_seconds: Optional[int] = Field(default=None, ge=10, le=86400)
    batch_min: Optional[int] = Field(default=None, ge=0, le=100)
    batch_max: Optional[int] = Field(default=None, ge=1, le=200)
    image_probability: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    failure_rate: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class ExportBatchRequest(BaseModel):
    target_url: Optional[str] = None
    source_types: Optional[list[SourceType]] = None
    limit: int = Field(default=500, ge=1, le=5000)
    dry_run: bool = False
