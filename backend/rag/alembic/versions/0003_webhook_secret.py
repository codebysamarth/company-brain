"""store the webhook secret itself: HMAC-SHA256 signing (Req 8.6) needs the key, a hash of it cannot sign

Revision ID: 0003_webhook_secret
Revises: 0002_unique_content_hash
Create Date: 2026-10-22 12:00:00.000000

No subscriber was ever registered (the endpoints did not exist), so the rename moves no data.
"""
from collections.abc import Sequence
from alembic import op


revision: str = '0003_webhook_secret'
down_revision: str | None = '0002_unique_content_hash'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column('webhook_subscribers', 'secret_hash', new_column_name='secret')


def downgrade() -> None:
    op.alter_column('webhook_subscribers', 'secret', new_column_name='secret_hash')
