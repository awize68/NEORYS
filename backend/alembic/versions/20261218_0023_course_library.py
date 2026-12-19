"""Espace Vie de classe : dossier « Cours » des élèves. Le prof choisit les documents visibles par ses élèves.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-18 20:00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0023'
down_revision: str | None = '0022'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Décoché par défaut : un document déposé pour le tuteur (sujet de contrôle, corrigé...) n'est pas montré.
    op.add_column('resource', sa.Column('student_visible', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column('resource', 'student_visible')
