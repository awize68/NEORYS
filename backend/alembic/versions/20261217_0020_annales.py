"""Bibliothèque d'annales par pays (« Préparer le Brevet / le Bac ») : sujets, questions préparées, travaux d'élèves.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-17 12:31:48.929876
"""
from __future__ import annotations

from collections.abc import Sequence

import pgvector.sqlalchemy  # noqa: F401  (type Vector utilisé par les migrations)
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = '0020'
down_revision: str | None = '0019'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('exam_paper',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('country_pack', sa.String(length=32), nullable=False),
    sa.Column('exam', sa.String(length=32), nullable=False),
    sa.Column('subject', sa.String(length=64), nullable=False),
    sa.Column('year', sa.Integer(), nullable=False),
    sa.Column('session', sa.String(length=120), nullable=True),
    sa.Column('title', sa.Text(), nullable=False),
    sa.Column('locale', sa.String(length=8), nullable=False),
    sa.Column('duration_min', sa.Integer(), nullable=False),
    sa.Column('points', sa.Float(), nullable=False),
    sa.Column('source_code', sa.String(length=64), nullable=False),
    sa.Column('source_url', sa.Text(), nullable=True),
    sa.Column('licence', sa.Text(), nullable=False),
    sa.Column('licence_checked_by', sa.UUID(), nullable=True),
    sa.Column('filename', sa.Text(), nullable=False),
    sa.Column('mime_type', sa.String(length=120), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('content', sa.LargeBinary(), nullable=False),
    sa.Column('blocks', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('error_message', sa.Text(), nullable=True),
    sa.Column('llm_call_id', sa.UUID(), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('published_by', sa.UUID(), nullable=True),
    sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('imported', 'preparing', 'review', 'published', 'failed', 'archived')", name=op.f('ck_exam_paper_status_values')),
    sa.ForeignKeyConstraint(['created_by'], ['app_user.id'], name=op.f('fk_exam_paper_created_by_app_user'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['licence_checked_by'], ['app_user.id'], name=op.f('fk_exam_paper_licence_checked_by_app_user'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['llm_call_id'], ['llm_call.id'], name=op.f('fk_exam_paper_llm_call_id_llm_call'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['published_by'], ['app_user.id'], name=op.f('fk_exam_paper_published_by_app_user'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_exam_paper')),
    sa.UniqueConstraint('country_pack', 'sha256', name='uq_exam_paper_file')
    )
    op.create_index(op.f('ix_exam_paper_country_pack'), 'exam_paper', ['country_pack'], unique=False)
    op.create_index(op.f('ix_exam_paper_created_by'), 'exam_paper', ['created_by'], unique=False)
    op.create_index(op.f('ix_exam_paper_licence_checked_by'), 'exam_paper', ['licence_checked_by'], unique=False)
    op.create_index(op.f('ix_exam_paper_llm_call_id'), 'exam_paper', ['llm_call_id'], unique=False)
    op.create_index(op.f('ix_exam_paper_published_by'), 'exam_paper', ['published_by'], unique=False)
    op.create_table('exam_attempt',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('paper_id', sa.UUID(), nullable=False),
    sa.Column('student_id', sa.UUID(), nullable=False),
    sa.Column('mode', sa.String(length=16), nullable=False),
    sa.Column('deadline', sa.DateTime(timezone=True), nullable=True),
    sa.Column('submitted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('answers', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('score', sa.Float(), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("mode IN ('practice', 'mock')", name=op.f('ck_exam_attempt_mode_values')),
    sa.ForeignKeyConstraint(['paper_id'], ['exam_paper.id'], name=op.f('fk_exam_attempt_paper_id_exam_paper'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['student_id'], ['app_user.id'], name=op.f('fk_exam_attempt_student_id_app_user'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_exam_attempt'))
    )
    op.create_index(op.f('ix_exam_attempt_paper_id'), 'exam_attempt', ['paper_id'], unique=False)
    op.create_index(op.f('ix_exam_attempt_student_id'), 'exam_attempt', ['student_id'], unique=False)
    op.create_table('exam_question',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('paper_id', sa.UUID(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('number', sa.String(length=32), nullable=False),
    sa.Column('exercise', sa.Text(), nullable=True),
    sa.Column('statement', sa.Text(), nullable=False),
    sa.Column('points', sa.Float(), nullable=True),
    sa.Column('answer_kind', sa.String(length=16), nullable=False),
    sa.Column('expected', sa.Text(), nullable=True),
    sa.Column('prep', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('validated_by', sa.UUID(), nullable=True),
    sa.Column('validated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('embedding', pgvector.sqlalchemy.vector.VECTOR(dim=1024), nullable=True),
    sa.Column('embedding_model', sa.String(length=64), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("answer_kind IN ('value', 'expression', 'open')", name=op.f('ck_exam_question_answer_kind_values')),
    sa.ForeignKeyConstraint(['paper_id'], ['exam_paper.id'], name=op.f('fk_exam_question_paper_id_exam_paper'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['validated_by'], ['app_user.id'], name=op.f('fk_exam_question_validated_by_app_user'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_exam_question')),
    sa.UniqueConstraint('paper_id', 'number', name=op.f('uq_exam_question_paper_id'))
    )
    op.create_index(op.f('ix_exam_question_paper_id'), 'exam_question', ['paper_id'], unique=False)
    op.create_index(op.f('ix_exam_question_validated_by'), 'exam_question', ['validated_by'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_exam_question_validated_by'), table_name='exam_question')
    op.drop_index(op.f('ix_exam_question_paper_id'), table_name='exam_question')
    op.drop_table('exam_question')
    op.drop_index(op.f('ix_exam_attempt_student_id'), table_name='exam_attempt')
    op.drop_index(op.f('ix_exam_attempt_paper_id'), table_name='exam_attempt')
    op.drop_table('exam_attempt')
    op.drop_index(op.f('ix_exam_paper_published_by'), table_name='exam_paper')
    op.drop_index(op.f('ix_exam_paper_llm_call_id'), table_name='exam_paper')
    op.drop_index(op.f('ix_exam_paper_licence_checked_by'), table_name='exam_paper')
    op.drop_index(op.f('ix_exam_paper_created_by'), table_name='exam_paper')
    op.drop_index(op.f('ix_exam_paper_country_pack'), table_name='exam_paper')
    op.drop_table('exam_paper')
