"""connections: one row per connected source (OAuth token, pending install state, last sync) for the Connect tab

Revision ID: 0004_connections
Revises: 0003_webhook_secret
Create Date: 2026-11-01 12:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0004_connections'
down_revision: str | None = '0003_webhook_secret'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'connections',
        sa.Column('provider', sa.String(length=20), primary_key=True),
        sa.Column('access_token', sa.Text(), nullable=True),
        sa.Column('refresh_token', sa.Text(), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('account', sa.String(length=255), nullable=True),
        sa.Column('connected_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('oauth_state', sa.String(length=64), nullable=True),
        sa.Column('oauth_state_expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_sync_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_sync_result', sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table('connections')
