"""Tableau de bord unique (lot S2) : état et ordre des chapitres d'un enseignement.

Les chapitres déjà rattachés sont publiés (comportement inchangé pour les élèves) ; leur ordre suit le code.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-16 13:00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0012'
down_revision: str | None = '0011'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('course_pack', sa.Column('status', sa.String(16), server_default='draft', nullable=False))
    op.add_column('course_pack', sa.Column('position', sa.Integer(), server_default='0', nullable=False))
    op.add_column('course_pack', sa.Column('published_at', sa.DateTime(timezone=True)))
    op.create_check_constraint(op.f('ck_course_pack_status_values'), 'course_pack',
                               "status IN ('draft', 'to_validate', 'published')")
    op.execute("""UPDATE course_pack cp SET status = 'published', published_at = now(), position = r.n
                  FROM (SELECT cp2.course_id, cp2.pack_id,
                               row_number() OVER (PARTITION BY cp2.course_id ORDER BY p.code) - 1 AS n
                        FROM course_pack cp2 JOIN chapter_pack p ON p.id = cp2.pack_id) r
                  WHERE r.course_id = cp.course_id AND r.pack_id = cp.pack_id""")


def downgrade() -> None:
    op.drop_constraint(op.f('ck_course_pack_status_values'), 'course_pack', type_='check')
    op.drop_column('course_pack', 'published_at')
    op.drop_column('course_pack', 'position')
    op.drop_column('course_pack', 'status')
