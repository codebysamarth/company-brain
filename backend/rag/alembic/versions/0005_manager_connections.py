"""managers + per-manager connections: each manager connects their own Slack, Notion, Gmail and Jira via one link

The company-wide `connections` table (one row per source) is replaced by one row per (manager, source). Its rows are
dropped: they held at most a company-wide install, which a manager link replaces.

Revision ID: 0005_manager_connections
Revises: 0004_connections
Create Date: 2026-11-01 18:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0005_manager_connections'
down_revision: str | None = '0004_connections'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _token_columns() -> list[sa.Column]:
    return [
        sa.Column('access_token', sa.Text(), nullable=True),
        sa.Column('refresh_token', sa.Text(), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('account', sa.String(length=255), nullable=True),
        sa.Column('connected_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('oauth_state', sa.String(length=64), nullable=True),
        sa.Column('oauth_state_expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_sync_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_sync_result', sa.JSON(), nullable=True),
    ]


def upgrade() -> None:
    op.drop_table('connections')
    op.create_table(
        'managers',
        sa.Column('id', sa.String(length=64), primary_key=True),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        'connections',
        sa.Column('manager_id', sa.String(length=64), sa.ForeignKey('managers.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('provider', sa.String(length=20), primary_key=True),
        *_token_columns(),
    )


def downgrade() -> None:
    op.drop_table('connections')
    op.drop_table('managers')
    op.create_table('connections', sa.Column('provider', sa.String(length=20), primary_key=True), *_token_columns())
