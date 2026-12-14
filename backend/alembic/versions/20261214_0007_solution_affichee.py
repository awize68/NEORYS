"""Porte de sortie du tuteur : une demande d'indice de niveau 5 trace une solution affichée.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-14 16:30:00
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = '0007'
down_revision: str | None = '0006'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f('ck_hint_request_level_range'), 'hint_request', type_='check')
    op.create_check_constraint(op.f('ck_hint_request_level_range'), 'hint_request', 'level BETWEEN 1 AND 5')


def downgrade() -> None:
    op.execute("DELETE FROM hint_request WHERE level = 5")
    op.drop_constraint(op.f('ck_hint_request_level_range'), 'hint_request', type_='check')
    op.create_check_constraint(op.f('ck_hint_request_level_range'), 'hint_request', 'level BETWEEN 1 AND 4')
