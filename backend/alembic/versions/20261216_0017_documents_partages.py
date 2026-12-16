"""Documents partagés entre les classes d'une progression (sans copie).

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-16 19:00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0017'
down_revision: str | None = '0016'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('resource_course',
        sa.Column('resource_id', sa.UUID(), nullable=False),
        sa.Column('course_id', sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(['resource_id'], ['resource.id'], name=op.f('fk_resource_course_resource_id_resource'),
                                ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['course_id'], ['course.id'], name=op.f('fk_resource_course_course_id_course'),
                                ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('resource_id', 'course_id', name=op.f('pk_resource_course')),
    )
    op.create_index(op.f('ix_resource_course_course_id'), 'resource_course', ['course_id'])
    # Reprise : chaque document sert sa classe et toutes les classes de la même progression.
    op.execute("""
        INSERT INTO resource_course (resource_id, course_id)
        SELECT DISTINCT r.id, c2.id FROM resource r
        JOIN course c ON c.id = r.course_id
        JOIN course c2 ON c2.id = c.id OR (c.plan_id IS NOT NULL AND c2.plan_id = c.plan_id)
    """)


def downgrade() -> None:
    op.drop_index(op.f('ix_resource_course_course_id'), 'resource_course')
    op.drop_table('resource_course')
