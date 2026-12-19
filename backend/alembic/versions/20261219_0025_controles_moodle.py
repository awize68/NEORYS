"""Contrôles préparés avec NEORYS et passés dans Moodle : questions validées par le prof, résultats lus
question par question (docs/29-controles-moodle.md).

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-19 12:00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0025'
down_revision: str | None = '0024'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_RLS = ("class_test", "class_test_result")


def upgrade() -> None:
    op.create_table('class_test',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('institution_id', sa.UUID(), nullable=False),
    sa.Column('course_id', sa.UUID(), nullable=False),
    sa.Column('pack_id', sa.UUID(), nullable=False),
    sa.Column('ref', sa.String(length=16), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('competencies', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('questions', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('validated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('validated_by', sa.UUID(), nullable=True),
    sa.Column('moodle_quiz_id', sa.String(length=64), nullable=True),
    sa.Column('moodle_quiz_name', sa.String(length=300), nullable=True),
    sa.Column('last_read_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('draft', 'validated')", name=op.f('ck_class_test_status_values')),
    sa.ForeignKeyConstraint(['course_id'], ['course.id'], name=op.f('fk_class_test_course_id_course'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['created_by'], ['app_user.id'], name=op.f('fk_class_test_created_by_app_user'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['institution_id'], ['institution.id'], name=op.f('fk_class_test_institution_id_institution'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['pack_id'], ['chapter_pack.id'], name=op.f('fk_class_test_pack_id_chapter_pack'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['validated_by'], ['app_user.id'], name=op.f('fk_class_test_validated_by_app_user'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_class_test')),
    sa.UniqueConstraint('ref', name=op.f('uq_class_test_ref'))
    )
    op.create_index(op.f('ix_class_test_course_id'), 'class_test', ['course_id'], unique=False)
    op.create_index(op.f('ix_class_test_institution_id'), 'class_test', ['institution_id'], unique=False)
    op.create_index(op.f('ix_class_test_pack_id'), 'class_test', ['pack_id'], unique=False)
    op.create_table('class_test_result',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('institution_id', sa.UUID(), nullable=False),
    sa.Column('test_id', sa.UUID(), nullable=False),
    sa.Column('student_id', sa.UUID(), nullable=False),
    sa.Column('attempt', sa.String(length=64), nullable=False),
    sa.Column('question', sa.String(length=32), nullable=False),
    sa.Column('competency', sa.String(length=32), nullable=False),
    sa.Column('fraction', sa.Float(), nullable=True),
    sa.Column('choice', sa.String(length=200), nullable=True),
    sa.Column('misconception', sa.String(length=32), nullable=True),
    sa.Column('answered_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('event_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['event_id'], ['learning_event.id'], name=op.f('fk_class_test_result_event_id_learning_event'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['institution_id'], ['institution.id'], name=op.f('fk_class_test_result_institution_id_institution'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['student_id'], ['app_user.id'], name=op.f('fk_class_test_result_student_id_app_user'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['test_id'], ['class_test.id'], name=op.f('fk_class_test_result_test_id_class_test'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_class_test_result')),
    sa.UniqueConstraint('test_id', 'student_id', 'attempt', 'question', name='uq_class_test_result_attempt_question')
    )
    op.create_index(op.f('ix_class_test_result_institution_id'), 'class_test_result', ['institution_id'], unique=False)
    op.create_index(op.f('ix_class_test_result_student_id'), 'class_test_result', ['student_id'], unique=False)
    op.create_index(op.f('ix_class_test_result_test_id'), 'class_test_result', ['test_id'], unique=False)
    for table in NEW_RLS:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING (neorys_scope_allows(institution_id)) "
                   f"WITH CHECK (neorys_scope_allows(institution_id))")


def downgrade() -> None:
    for table in NEW_RLS:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
    op.drop_index(op.f('ix_class_test_result_test_id'), table_name='class_test_result')
    op.drop_index(op.f('ix_class_test_result_student_id'), table_name='class_test_result')
    op.drop_index(op.f('ix_class_test_result_institution_id'), table_name='class_test_result')
    op.drop_table('class_test_result')
    op.drop_index(op.f('ix_class_test_pack_id'), table_name='class_test')
    op.drop_index(op.f('ix_class_test_institution_id'), table_name='class_test')
    op.drop_index(op.f('ix_class_test_course_id'), table_name='class_test')
    op.drop_table('class_test')
