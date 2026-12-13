"""Indices progressifs du tuteur : échelles d'indices (pack), demandes d'indices (traces) et niveau d'indice des preuves.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-13 21:20:09.950169
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0004'
down_revision: str | None = '0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('hint_ladder',
    sa.Column('misconception_id', sa.UUID(), nullable=True),
    sa.Column('competency_id', sa.UUID(), nullable=True),
    sa.Column('nudge', sa.Text(), nullable=False),
    sa.Column('nudge_error', sa.Text(), nullable=True),
    sa.Column('rule', sa.Text(), nullable=False),
    sa.Column('method_code', sa.String(length=64), nullable=True),
    sa.Column('example', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('code', sa.String(length=64), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('provenance_type', sa.String(length=32), nullable=False),
    sa.Column('provenance_ref', sa.Text(), nullable=True),
    sa.Column('provenance_detail', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('validation_status', sa.String(length=16), nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('pack_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("provenance_type IN ('document', 'teacher', 'rule', 'ai', 'student_response', 'import')", name=op.f('ck_hint_ladder_provenance_type_values')),
    sa.CheckConstraint("validation_status IN ('proposed', 'validated', 'to_review', 'rejected')", name=op.f('ck_hint_ladder_validation_status_values')),
    sa.ForeignKeyConstraint(['competency_id'], ['competency.id'], name=op.f('fk_hint_ladder_competency_id_competency'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['created_by'], ['app_user.id'], name=op.f('fk_hint_ladder_created_by_app_user'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['misconception_id'], ['misconception.id'], name=op.f('fk_hint_ladder_misconception_id_misconception'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['pack_id'], ['chapter_pack.id'], name=op.f('fk_hint_ladder_pack_id_chapter_pack'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_hint_ladder')),
    sa.UniqueConstraint('pack_id', 'code', name='uq_hint_ladder_pack_code')
    )
    op.create_index(op.f('ix_hint_ladder_competency_id'), 'hint_ladder', ['competency_id'], unique=False)
    op.create_index(op.f('ix_hint_ladder_misconception_id'), 'hint_ladder', ['misconception_id'], unique=False)
    op.create_index(op.f('ix_hint_ladder_pack_id'), 'hint_ladder', ['pack_id'], unique=False)
    op.create_table('hint_request',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('student_id', sa.UUID(), nullable=False),
    sa.Column('course_id', sa.UUID(), nullable=False),
    sa.Column('session_id', sa.UUID(), nullable=True),
    sa.Column('activity_id', sa.UUID(), nullable=False),
    sa.Column('attempt_id', sa.UUID(), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('steps', sa.ARRAY(sa.Text()), nullable=True),
    sa.Column('situation', sa.String(length=16), nullable=False),
    sa.Column('level', sa.Integer(), nullable=False),
    sa.Column('focus', sa.String(length=64), nullable=False),
    sa.Column('ladder_id', sa.UUID(), nullable=True),
    sa.Column('misconception_id', sa.UUID(), nullable=True),
    sa.Column('competency_id', sa.UUID(), nullable=True),
    sa.Column('line', sa.Integer(), nullable=True),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('rephrased_text', sa.Text(), nullable=True),
    sa.Column('llm_call_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('level BETWEEN 1 AND 4', name=op.f('ck_hint_request_level_range')),
    sa.ForeignKeyConstraint(['activity_id'], ['activity.id'], name=op.f('fk_hint_request_activity_id_activity'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['competency_id'], ['competency.id'], name=op.f('fk_hint_request_competency_id_competency'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['course_id'], ['course.id'], name=op.f('fk_hint_request_course_id_course'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['ladder_id'], ['hint_ladder.id'], name=op.f('fk_hint_request_ladder_id_hint_ladder'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['llm_call_id'], ['llm_call.id'], name=op.f('fk_hint_request_llm_call_id_llm_call'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['misconception_id'], ['misconception.id'], name=op.f('fk_hint_request_misconception_id_misconception'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['session_id'], ['learning_session.id'], name=op.f('fk_hint_request_session_id_learning_session'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['student_id'], ['app_user.id'], name=op.f('fk_hint_request_student_id_app_user'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_hint_request'))
    )
    op.create_index(op.f('ix_hint_request_activity_id'), 'hint_request', ['activity_id'], unique=False)
    op.create_index(op.f('ix_hint_request_attempt_id'), 'hint_request', ['attempt_id'], unique=False)
    op.create_index(op.f('ix_hint_request_competency_id'), 'hint_request', ['competency_id'], unique=False)
    op.create_index(op.f('ix_hint_request_course_id'), 'hint_request', ['course_id'], unique=False)
    op.create_index(op.f('ix_hint_request_ladder_id'), 'hint_request', ['ladder_id'], unique=False)
    op.create_index(op.f('ix_hint_request_llm_call_id'), 'hint_request', ['llm_call_id'], unique=False)
    op.create_index(op.f('ix_hint_request_misconception_id'), 'hint_request', ['misconception_id'], unique=False)
    op.create_index(op.f('ix_hint_request_session_id'), 'hint_request', ['session_id'], unique=False)
    op.create_index(op.f('ix_hint_request_student_id'), 'hint_request', ['student_id'], unique=False)
    op.add_column('evidence', sa.Column('hint_level', sa.Integer(), server_default='0', nullable=False))


def downgrade() -> None:
    op.drop_column('evidence', 'hint_level')
    op.drop_index(op.f('ix_hint_request_student_id'), table_name='hint_request')
    op.drop_index(op.f('ix_hint_request_session_id'), table_name='hint_request')
    op.drop_index(op.f('ix_hint_request_misconception_id'), table_name='hint_request')
    op.drop_index(op.f('ix_hint_request_llm_call_id'), table_name='hint_request')
    op.drop_index(op.f('ix_hint_request_ladder_id'), table_name='hint_request')
    op.drop_index(op.f('ix_hint_request_course_id'), table_name='hint_request')
    op.drop_index(op.f('ix_hint_request_competency_id'), table_name='hint_request')
    op.drop_index(op.f('ix_hint_request_attempt_id'), table_name='hint_request')
    op.drop_index(op.f('ix_hint_request_activity_id'), table_name='hint_request')
    op.drop_table('hint_request')
    op.drop_index(op.f('ix_hint_ladder_pack_id'), table_name='hint_ladder')
    op.drop_index(op.f('ix_hint_ladder_misconception_id'), table_name='hint_ladder')
    op.drop_index(op.f('ix_hint_ladder_competency_id'), table_name='hint_ladder')
    op.drop_table('hint_ladder')
