"""Connexion par l'ENT (Keycloak) et traces xAPI.

Identifiants opaques reçus de l'ENT, UAI de l'établissement, code ENT des classes, et déclarations xAPI
pseudonymisées écrites avec chaque trace.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-15 15:00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0010'
down_revision: str | None = '0009'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Une base où la branche Keycloak seule a déjà été appliquée (sous le numéro 0009) a déjà ces tables :
    # après `alembic stamp 0008`, la mise à jour passe sans les recréer.
    insp = sa.inspect(op.get_bind())
    if insp.has_table('external_identity'):
        return
    op.create_table('external_identity',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('provider', sa.String(length=64), nullable=False),
    sa.Column('subject', sa.String(length=255), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('last_login_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['app_user.id'], name=op.f('fk_external_identity_user_id_app_user'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_external_identity')),
    sa.UniqueConstraint('provider', 'subject', name='uq_external_identity_provider_subject')
    )
    op.create_index(op.f('ix_external_identity_user_id'), 'external_identity', ['user_id'], unique=False)
    op.create_table('xapi_statement',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('source_type', sa.String(length=32), nullable=False),
    sa.Column('source_id', sa.UUID(), nullable=False),
    sa.Column('student_id', sa.UUID(), nullable=False),
    sa.Column('actor', sa.String(length=64), nullable=False),
    sa.Column('verb', sa.String(length=255), nullable=False),
    sa.Column('object_id', sa.String(length=512), nullable=False),
    sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False),
    sa.Column('statement', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('stored_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('forwarded_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['student_id'], ['app_user.id'], name=op.f('fk_xapi_statement_student_id_app_user'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_xapi_statement')),
    sa.UniqueConstraint('source_type', 'source_id', name='uq_xapi_statement_source')
    )
    op.create_index(op.f('ix_xapi_statement_actor'), 'xapi_statement', ['actor'], unique=False)
    op.create_index(op.f('ix_xapi_statement_student_id'), 'xapi_statement', ['student_id'], unique=False)
    op.create_index(op.f('ix_xapi_statement_timestamp'), 'xapi_statement', ['timestamp'], unique=False)
    op.add_column('institution', sa.Column('uai', sa.String(length=16), nullable=True))
    op.create_unique_constraint(op.f('uq_institution_uai'), 'institution', ['uai'])
    op.add_column('student_group', sa.Column('ent_code', sa.String(length=64), nullable=True))
    op.create_unique_constraint('uq_student_group_ent_code', 'student_group', ['institution_id', 'ent_code'])


def downgrade() -> None:
    op.drop_constraint('uq_student_group_ent_code', 'student_group', type_='unique')
    op.drop_column('student_group', 'ent_code')
    op.drop_constraint(op.f('uq_institution_uai'), 'institution', type_='unique')
    op.drop_column('institution', 'uai')
    op.drop_index(op.f('ix_xapi_statement_timestamp'), table_name='xapi_statement')
    op.drop_index(op.f('ix_xapi_statement_student_id'), table_name='xapi_statement')
    op.drop_index(op.f('ix_xapi_statement_actor'), table_name='xapi_statement')
    op.drop_table('xapi_statement')
    op.drop_index(op.f('ix_external_identity_user_id'), table_name='external_identity')
    op.drop_table('external_identity')
