"""Résumé de cours côté élève : fiches méthodes (étapes, astuces, exemples résolus) et formulation élève des compétences.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-13 20:21:04.554967
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('method',
    sa.Column('kind', sa.String(length=16), nullable=False, server_default='method'),
    sa.Column('label', sa.String(length=300), nullable=False),
    sa.Column('summary', sa.Text(), nullable=False),
    sa.Column('order', sa.Integer(), nullable=False),
    sa.Column('steps', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('tips', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('examples', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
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
    sa.CheckConstraint("kind IN ('essential', 'method')", name=op.f('ck_method_kind_values')),
    sa.CheckConstraint("provenance_type IN ('document', 'teacher', 'rule', 'ai', 'student_response', 'import')", name=op.f('ck_method_provenance_type_values')),
    sa.CheckConstraint("validation_status IN ('proposed', 'validated', 'to_review', 'rejected')", name=op.f('ck_method_validation_status_values')),
    sa.ForeignKeyConstraint(['created_by'], ['app_user.id'], name=op.f('fk_method_created_by_app_user'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['pack_id'], ['chapter_pack.id'], name=op.f('fk_method_pack_id_chapter_pack'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_method')),
    sa.UniqueConstraint('pack_id', 'code', name='uq_method_pack_code')
    )
    op.create_index(op.f('ix_method_pack_id'), 'method', ['pack_id'], unique=False)
    op.create_table('method_competency',
    sa.Column('method_id', sa.UUID(), nullable=False),
    sa.Column('competency_id', sa.UUID(), nullable=False),
    sa.Column('order', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['competency_id'], ['competency.id'], name=op.f('fk_method_competency_competency_id_competency'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['method_id'], ['method.id'], name=op.f('fk_method_competency_method_id_method'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('method_id', 'competency_id', name=op.f('pk_method_competency'))
    )
    op.add_column('competency', sa.Column('student_label', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('competency', 'student_label')
    op.drop_table('method_competency')
    op.drop_index(op.f('ix_method_pack_id'), table_name='method')
    op.drop_table('method')
