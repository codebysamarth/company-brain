"""make documents.raw_content_hash unique (content deduplication)

Revision ID: 0002_unique_content_hash
Revises: 0001_initial_schema
Create Date: 2026-10-18 21:00:00.000000

Fails if duplicate hashes already exist: run `scripts/dedupe_documents.py --apply` first.
"""
from collections.abc import Sequence
from alembic import op


revision: str = '0002_unique_content_hash'
down_revision: str | None = '0001_initial_schema'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index('ix_documents_raw_content_hash', table_name='documents')
    op.create_index('ix_documents_raw_content_hash', 'documents', ['raw_content_hash'], unique=True)


def downgrade() -> None:
    op.drop_index('ix_documents_raw_content_hash', table_name='documents')
    op.create_index('ix_documents_raw_content_hash', 'documents', ['raw_content_hash'])
