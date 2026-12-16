"""Socle multi-pays (lot S0) : pays, organisations, années scolaires, identifiants externes, rôles sur périmètre,
réglages en cascade, co-enseignement et cloisonnement par établissement (RLS).

Reprise des données : chaque pays déjà utilisé reçoit une ligne `country` ; chaque pays, une organisation par
défaut ; chaque établissement, une année scolaire « en cours » ; l'UAI et le code ENT des classes passent dans
`external_ref` ; `institution.settings` passe dans `setting` ; chaque compte reçoit le rôle sur périmètre qui
correspond à son rôle principal.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-16 10:30:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0011'
down_revision: str | None = '0010'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RLS_TABLES = {"institution": "id", "school_year": "institution_id", "student_group": "institution_id",
              "course": "institution_id", "app_user": "institution_id"}
SCOPES = "'platform', 'country', 'organization', 'institution', 'group', 'course'"


def _ts():
    return sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False)


def upgrade() -> None:
    op.create_table('country',
        sa.Column('code', sa.String(2), primary_key=True),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('default_locale', sa.String(16), nullable=False),
        sa.Column('pack_code', sa.String(100)),
        sa.Column('pack_version', sa.String(32)),
        sa.Column('legal_profile', postgresql.JSONB()),
        _ts(), sa.PrimaryKeyConstraint('code', name='pk_country'))
    op.create_table('organization',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('code', sa.String(64), nullable=False),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('kind', sa.String(32), nullable=False),
        sa.Column('country_code', sa.String(2)),
        sa.Column('parent_id', sa.UUID()),
        _ts(),
        sa.ForeignKeyConstraint(['country_code'], ['country.code'], name='fk_organization_country_code_country',
                                ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['parent_id'], ['organization.id'], name='fk_organization_parent_id_organization',
                                ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name='pk_organization'),
        sa.UniqueConstraint('code', name='uq_organization_code'))
    op.create_index('ix_organization_country_code', 'organization', ['country_code'])
    op.create_index('ix_organization_parent_id', 'organization', ['parent_id'])

    # --- pays et organisations par défaut pour les établissements existants
    op.execute("UPDATE institution SET country = upper(country)")
    op.execute("""INSERT INTO country (code, name, default_locale)
                  SELECT DISTINCT country, country, CASE WHEN country = 'FR' THEN 'fr' ELSE 'en' END FROM institution""")
    op.execute("""INSERT INTO organization (id, code, name, kind, country_code)
                  SELECT gen_random_uuid(), 'ORG-DEFAULT-' || code, 'Organisation par défaut (' || code || ')',
                         'standalone', code FROM country""")
    op.add_column('institution', sa.Column('organization_id', sa.UUID()))
    op.add_column('institution', sa.Column('timezone', sa.String(64)))
    op.execute("""UPDATE institution i SET organization_id = o.id FROM organization o
                  WHERE o.code = 'ORG-DEFAULT-' || i.country""")
    op.alter_column('institution', 'organization_id', nullable=False)
    op.create_index('ix_institution_organization_id', 'institution', ['organization_id'])
    op.create_index('ix_institution_country', 'institution', ['country'])
    op.create_foreign_key('fk_institution_organization_id_organization', 'institution', 'organization',
                          ['organization_id'], ['id'], ondelete='RESTRICT')
    op.create_foreign_key('fk_institution_country_country', 'institution', 'country', ['country'], ['code'],
                          ondelete='RESTRICT')
    op.drop_constraint(op.f('ck_institution_type_values'), 'institution', type_='check')
    op.alter_column('institution', 'type', type_=sa.String(32))
    op.alter_column('institution', 'country', server_default=None)

    # --- années scolaires
    op.create_table('school_year',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('institution_id', sa.UUID(), nullable=False),
        sa.Column('code', sa.String(32), nullable=False),
        sa.Column('label', sa.String(100), nullable=False),
        sa.Column('starts_on', sa.Date()),
        sa.Column('ends_on', sa.Date()),
        sa.Column('periods', postgresql.JSONB()),
        sa.Column('status', sa.String(16), nullable=False),
        _ts(),
        sa.CheckConstraint("status IN ('planned', 'active', 'archived')", name=op.f('ck_school_year_status_values')),
        sa.ForeignKeyConstraint(['institution_id'], ['institution.id'], name='fk_school_year_institution_id_institution',
                                ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name='pk_school_year'),
        sa.UniqueConstraint('institution_id', 'code', name='uq_school_year_institution_code'))
    op.create_index('ix_school_year_institution_id', 'school_year', ['institution_id'])
    op.execute("""INSERT INTO school_year (id, institution_id, code, label, status)
                  SELECT gen_random_uuid(), id, 'CURRENT', 'Année en cours', 'active' FROM institution""")
    op.add_column('student_group', sa.Column('school_year_id', sa.UUID()))
    op.add_column('student_group', sa.Column('level', sa.String(32)))
    op.execute("""UPDATE student_group g SET school_year_id = y.id FROM school_year y
                  WHERE y.institution_id = g.institution_id""")
    op.create_index('ix_student_group_school_year_id', 'student_group', ['school_year_id'])
    op.create_foreign_key('fk_student_group_school_year_id_school_year', 'student_group', 'school_year',
                          ['school_year_id'], ['id'], ondelete='RESTRICT')

    # --- identifiants externes (UAI, code ENT des classes)
    op.create_table('external_ref',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('system', sa.String(64), nullable=False),
        sa.Column('object_type', sa.String(32), nullable=False),
        sa.Column('object_id', sa.UUID(), nullable=False),
        sa.Column('scope_id', sa.UUID()),
        sa.Column('value', sa.String(255), nullable=False),
        _ts(),
        sa.PrimaryKeyConstraint('id', name='pk_external_ref'),
        sa.UniqueConstraint('system', 'object_type', 'scope_id', 'value', name='uq_external_ref_value',
                            postgresql_nulls_not_distinct=True),
        sa.UniqueConstraint('system', 'object_type', 'object_id', name='uq_external_ref_object'))
    op.create_index('ix_external_ref_object_id', 'external_ref', ['object_id'])
    op.execute("""INSERT INTO external_ref (id, system, object_type, object_id, value)
                  SELECT gen_random_uuid(), 'uai', 'institution', id, uai FROM institution WHERE uai IS NOT NULL""")
    op.execute("""INSERT INTO external_ref (id, system, object_type, object_id, scope_id, value)
                  SELECT gen_random_uuid(), 'ent:div', 'group', id, institution_id, ent_code
                  FROM student_group WHERE ent_code IS NOT NULL""")
    op.drop_constraint('uq_student_group_ent_code', 'student_group', type_='unique')
    op.drop_column('student_group', 'ent_code')
    op.drop_constraint('uq_institution_uai', 'institution', type_='unique')
    op.drop_column('institution', 'uai')

    # --- réglages en cascade
    op.create_table('setting',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('scope_type', sa.String(16), nullable=False),
        sa.Column('scope_key', sa.String(64), nullable=False),
        sa.Column('key', sa.String(100), nullable=False),
        sa.Column('value', postgresql.JSONB(), nullable=True),
        sa.Column('locked', sa.Boolean(), nullable=False),
        sa.Column('updated_by', sa.UUID()),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint(f"scope_type IN ({SCOPES})", name=op.f('ck_setting_scope_type_values')),
        sa.ForeignKeyConstraint(['updated_by'], ['app_user.id'], name='fk_setting_updated_by_app_user',
                                ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name='pk_setting'),
        sa.UniqueConstraint('scope_type', 'scope_key', 'key', name='uq_setting_scope_key'))
    op.execute("""INSERT INTO setting (id, scope_type, scope_key, key, value, locked)
                  SELECT gen_random_uuid(), 'institution', i.id::text, kv.key, kv.value, false
                  FROM institution i, jsonb_each(i.settings) kv WHERE i.settings IS NOT NULL""")
    op.drop_column('institution', 'settings')

    # --- rôles sur périmètre
    op.create_table('role_assignment',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('role', sa.String(32), nullable=False),
        sa.Column('scope_type', sa.String(16), nullable=False),
        sa.Column('scope_key', sa.String(64), nullable=False),
        sa.Column('granted_by', sa.UUID()),
        _ts(),
        sa.CheckConstraint(f"scope_type IN ({SCOPES})", name=op.f('ck_role_assignment_scope_type_values')),
        sa.ForeignKeyConstraint(['user_id'], ['app_user.id'], name='fk_role_assignment_user_id_app_user',
                                ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['granted_by'], ['app_user.id'], name='fk_role_assignment_granted_by_app_user',
                                ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name='pk_role_assignment'),
        sa.UniqueConstraint('user_id', 'role', 'scope_type', 'scope_key', name='uq_role_assignment'))
    op.create_index('ix_role_assignment_user_id', 'role_assignment', ['user_id'])
    op.execute("""INSERT INTO role_assignment (id, user_id, role, scope_type, scope_key)
                  SELECT gen_random_uuid(), id,
                         CASE role WHEN 'admin' THEN CASE WHEN institution_id IS NULL THEN 'platform_admin'
                                                          ELSE 'school_admin' END
                                   ELSE role END,
                         CASE WHEN role = 'admin' AND institution_id IS NULL THEN 'platform' ELSE 'institution' END,
                         coalesce(institution_id::text, '')
                  FROM app_user WHERE deleted_at IS NULL""")

    # --- co-enseignement
    op.create_table('course_teacher',
        sa.Column('course_id', sa.UUID(), nullable=False),
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('role', sa.String(16), nullable=False),
        sa.ForeignKeyConstraint(['course_id'], ['course.id'], name='fk_course_teacher_course_id_course',
                                ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['app_user.id'], name='fk_course_teacher_user_id_app_user',
                                ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('course_id', 'user_id', name='pk_course_teacher'))
    op.create_index('ix_course_teacher_user_id', 'course_teacher', ['user_id'])
    op.execute("""INSERT INTO course_teacher (course_id, user_id, role)
                  SELECT id, teacher_id, 'main' FROM course WHERE teacher_id IS NOT NULL""")

    # --- cloisonnement par établissement (RLS)
    op.execute("""CREATE FUNCTION neorys_scope_allows(inst uuid) RETURNS boolean LANGUAGE sql STABLE AS $$
        SELECT CASE coalesce(current_setting('neorys.scope', true), '')
                 WHEN '' THEN false
                 WHEN '*' THEN true
                 ELSE inst IS NOT NULL AND inst::text = ANY (string_to_array(current_setting('neorys.scope', true), ','))
               END
    $$""")
    for table, col in RLS_TABLES.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING (neorys_scope_allows({col})) "
                   f"WITH CHECK (neorys_scope_allows({col}))")


def downgrade() -> None:
    for table in RLS_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP FUNCTION IF EXISTS neorys_scope_allows(uuid)")
    op.drop_table('course_teacher')
    op.drop_table('role_assignment')
    op.add_column('institution', sa.Column('settings', postgresql.JSONB()))
    op.execute("""UPDATE institution i SET settings = s.obj FROM (
                    SELECT scope_key, jsonb_object_agg(key, value) obj FROM setting
                    WHERE scope_type = 'institution' GROUP BY scope_key) s WHERE s.scope_key = i.id::text""")
    op.drop_table('setting')
    op.add_column('institution', sa.Column('uai', sa.String(16)))
    op.add_column('student_group', sa.Column('ent_code', sa.String(64)))
    op.execute("""UPDATE institution i SET uai = r.value FROM external_ref r
                  WHERE r.system = 'uai' AND r.object_type = 'institution' AND r.object_id = i.id""")
    op.execute("""UPDATE student_group g SET ent_code = r.value FROM external_ref r
                  WHERE r.system = 'ent:div' AND r.object_type = 'group' AND r.object_id = g.id""")
    op.create_unique_constraint('uq_institution_uai', 'institution', ['uai'])
    op.create_unique_constraint('uq_student_group_ent_code', 'student_group', ['institution_id', 'ent_code'])
    op.drop_table('external_ref')
    op.drop_constraint('fk_student_group_school_year_id_school_year', 'student_group', type_='foreignkey')
    op.drop_column('student_group', 'level')
    op.drop_column('student_group', 'school_year_id')
    op.drop_table('school_year')
    op.drop_constraint('fk_institution_country_country', 'institution', type_='foreignkey')
    op.drop_constraint('fk_institution_organization_id_organization', 'institution', type_='foreignkey')
    op.drop_index('ix_institution_country', 'institution')
    op.drop_column('institution', 'timezone')
    op.drop_column('institution', 'organization_id')
    op.alter_column('institution', 'type', type_=sa.String(16))
    op.create_check_constraint(op.f('ck_institution_type_values'), 'institution', "type IN ('college', 'lycee', 'other')")
    op.drop_table('organization')
    op.drop_table('country')
