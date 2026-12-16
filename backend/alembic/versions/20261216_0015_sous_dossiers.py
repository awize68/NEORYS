"""Sous-dossiers d'un dossier de matière, gérés par l'enseignant.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-16 17:00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0015'
down_revision: str | None = '0014'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('course_section',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('course_id', sa.UUID(), nullable=False),
        sa.Column('title', sa.String(120), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['course_id'], ['course.id'], name=op.f('fk_course_section_course_id_course'),
                                ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_course_section')),
        sa.UniqueConstraint('course_id', 'title', name='uq_course_section_title'),
    )
    op.create_index(op.f('ix_course_section_course_id'), 'course_section', ['course_id'])
    op.add_column('course_pack', sa.Column('section_id', sa.UUID()))
    op.create_foreign_key(op.f('fk_course_pack_section_id_course_section'), 'course_pack', 'course_section',
                          ['section_id'], ['id'], ondelete='RESTRICT')


def downgrade() -> None:
    op.drop_constraint(op.f('fk_course_pack_section_id_course_section'), 'course_pack', type_='foreignkey')
    op.drop_column('course_pack', 'section_id')
    op.drop_index(op.f('ix_course_section_course_id'), 'course_section')
    op.drop_table('course_section')
