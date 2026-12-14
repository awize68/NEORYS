"""Recherche dans les cours (RAG) : modèle qui a produit le plongement de chaque passage.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-14 09:30:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0005'
down_revision: str | None = '0004'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('resource_chunk', sa.Column('embedding_model', sa.String(length=64), nullable=True))
    op.create_index('ix_resource_chunk_embedding_model', 'resource_chunk', ['resource_id', 'embedding_model'])


def downgrade() -> None:
    op.drop_index('ix_resource_chunk_embedding_model', table_name='resource_chunk')
    op.drop_column('resource_chunk', 'embedding_model')
