"""Recommandeur : remonter aux prérequis des classes précédentes.

Un prérequis porte sa classe (« 5e », « 4e ») et, s'il existe, la capsule interactive qui le reprend.
Une activité peut être un exercice de rappel sur un prérequis (sans compétence du chapitre).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-15 09:00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0008'
down_revision: str | None = '0007'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('prerequisite', sa.Column('level', sa.String(length=16), nullable=True))
    op.add_column('prerequisite', sa.Column('capsule', sa.String(length=120), nullable=True))
    op.add_column('activity', sa.Column('prerequisite_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f('fk_activity_prerequisite_id_prerequisite'), 'activity', 'prerequisite',
                          ['prerequisite_id'], ['id'], ondelete='SET NULL')
    op.create_index(op.f('ix_activity_prerequisite_id'), 'activity', ['prerequisite_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_activity_prerequisite_id'), table_name='activity')
    op.drop_constraint(op.f('fk_activity_prerequisite_id_prerequisite'), 'activity', type_='foreignkey')
    op.drop_column('activity', 'prerequisite_id')
    op.drop_column('prerequisite', 'capsule')
    op.drop_column('prerequisite', 'level')
