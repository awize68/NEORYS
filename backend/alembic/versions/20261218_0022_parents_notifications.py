"""Espace Vie de classe, lot VC1 : comptes parents (lien parent ↔ élève, téléphone) et notifications.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-18 15:30:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0022'
down_revision: str | None = '0021'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_RLS = {"guardianship": "institution_id", "notification": "institution_id"}


def upgrade() -> None:
    op.drop_constraint(op.f('ck_app_user_role_values'), 'app_user', type_='check')
    op.create_check_constraint(op.f('ck_app_user_role_values'), 'app_user', "role IN ('admin', 'teacher', 'student', 'parent')")
    op.add_column('app_user', sa.Column('phone', sa.String(length=32), nullable=True))

    op.create_table('guardianship',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('guardian_id', sa.UUID(), nullable=False),
        sa.Column('student_id', sa.UUID(), nullable=False),
        sa.Column('institution_id', sa.UUID(), nullable=False),
        sa.Column('relation', sa.String(length=16), nullable=False),
        sa.Column('legal', sa.Boolean(), nullable=False),
        sa.Column('receives_grades', sa.Boolean(), nullable=False),
        sa.Column('consent_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by', sa.UUID(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("relation IN ('mother', 'father', 'guardian', 'other')",
                           name=op.f('ck_guardianship_relation_values')),
        sa.ForeignKeyConstraint(['guardian_id'], ['app_user.id'], name=op.f('fk_guardianship_guardian_id_app_user'),
                                ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['student_id'], ['app_user.id'], name=op.f('fk_guardianship_student_id_app_user'),
                                ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['institution_id'], ['institution.id'],
                                name=op.f('fk_guardianship_institution_id_institution'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['created_by'], ['app_user.id'], name=op.f('fk_guardianship_created_by_app_user'),
                                ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_guardianship')),
        sa.UniqueConstraint('guardian_id', 'student_id', name='uq_guardianship_guardian_student'))
    for col in ('guardian_id', 'student_id', 'institution_id'):
        op.create_index(op.f(f'ix_guardianship_{col}'), 'guardianship', [col])

    op.create_table('notification',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('institution_id', sa.UUID(), nullable=True),
        sa.Column('kind', sa.String(length=32), nullable=False),
        sa.Column('params', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('link', sa.String(length=300), nullable=False),
        sa.Column('student_id', sa.UUID(), nullable=True),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('email_status', sa.String(length=16), nullable=False),
        sa.Column('deliver_after', sa.DateTime(timezone=True), nullable=True),
        sa.Column('email_sent_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('email_error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("kind IN ('grade.published', 'account.created', 'remediation.done', 'info')",
                           name=op.f('ck_notification_kind_values')),
        sa.CheckConstraint("email_status IN ('none', 'pending', 'sent', 'skipped', 'failed')",
                           name=op.f('ck_notification_email_status_values')),
        sa.ForeignKeyConstraint(['user_id'], ['app_user.id'], name=op.f('fk_notification_user_id_app_user'),
                                ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['institution_id'], ['institution.id'],
                                name=op.f('fk_notification_institution_id_institution'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['student_id'], ['app_user.id'], name=op.f('fk_notification_student_id_app_user'),
                                ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_notification')))
    op.create_index(op.f('ix_notification_user_id'), 'notification', ['user_id'])
    op.create_index(op.f('ix_notification_institution_id'), 'notification', ['institution_id'])
    op.create_index('ix_notification_email_pending', 'notification', ['deliver_after'],
                    postgresql_where=sa.text("email_status = 'pending'"))

    op.create_table('notification_pref',
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('kind', sa.String(length=32), nullable=False),
        sa.Column('email', sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['app_user.id'], name=op.f('fk_notification_pref_user_id_app_user'),
                                ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id', 'kind', name=op.f('pk_notification_pref')))

    for table, col in NEW_RLS.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING (neorys_scope_allows({col})) "
                   f"WITH CHECK (neorys_scope_allows({col}))")


def downgrade() -> None:
    for table in NEW_RLS:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
    op.drop_table('notification_pref')
    op.drop_table('notification')
    op.drop_table('guardianship')
    op.drop_column('app_user', 'phone')
    op.execute("DELETE FROM app_user WHERE role = 'parent'")
    op.drop_constraint(op.f('ck_app_user_role_values'), 'app_user', type_='check')
    op.create_check_constraint(op.f('ck_app_user_role_values'), 'app_user', "role IN ('admin', 'teacher', 'student')")
