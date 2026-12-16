"""Conseils à l'enseignant (lot S2 bis) : difficultés partagées par la classe, décision et mesure de l'effet.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-16 14:00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0013'
down_revision: str | None = '0012'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('teacher_advice',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('course_id', sa.UUID(), nullable=False),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('target_code', sa.String(64), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('share_at_open', sa.Float(), nullable=False),
        sa.Column('students_at_open', postgresql.JSONB(), nullable=False),
        sa.Column('aid', sa.String(32)),
        sa.Column('note', sa.Text()),
        sa.Column('decided_at', sa.DateTime(timezone=True)),
        sa.Column('decided_by', sa.UUID()),
        sa.Column('share_at_decision', sa.Float()),
        sa.Column('postponed_until', sa.DateTime(timezone=True)),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("status IN ('open', 'accepted', 'postponed', 'dismissed')",
                           name=op.f('ck_teacher_advice_status_values')),
        sa.CheckConstraint("kind IN ('misconception', 'activity')", name=op.f('ck_teacher_advice_kind_values')),
        sa.ForeignKeyConstraint(['course_id'], ['course.id'], name='fk_teacher_advice_course_id_course',
                                ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['decided_by'], ['app_user.id'], name='fk_teacher_advice_decided_by_app_user',
                                ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name='pk_teacher_advice'))
    op.create_index('ix_teacher_advice_course_id', 'teacher_advice', ['course_id'])


def downgrade() -> None:
    op.drop_table('teacher_advice')
