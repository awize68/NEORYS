"""Progressions par enseignant × niveau × matière, partagées par ses classes.

Les sous-dossiers (0015) et l'ordre des chapitres passent de la classe à la progression ; l'état de publication
reste par classe (course_pack.status). Reprise des données : une progression par (établissement, année, niveau,
matière, enseignant principal) ; les sous-dossiers de même nom sont fusionnés.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-16 18:00:00
"""
from __future__ import annotations

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0016'
down_revision: str | None = '0015'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('teaching_plan',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('institution_id', sa.UUID(), nullable=False),
        sa.Column('school_year_id', sa.UUID()),
        sa.Column('level', sa.String(32)),
        sa.Column('discipline', sa.String(64), nullable=False),
        sa.Column('owner_id', sa.UUID()),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['institution_id'], ['institution.id'],
                                name=op.f('fk_teaching_plan_institution_id_institution')),
        sa.ForeignKeyConstraint(['school_year_id'], ['school_year.id'],
                                name=op.f('fk_teaching_plan_school_year_id_school_year'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['owner_id'], ['app_user.id'], name=op.f('fk_teaching_plan_owner_id_app_user'),
                                ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_teaching_plan')),
    )
    op.add_column('course', sa.Column('plan_id', sa.UUID()))
    op.create_foreign_key(op.f('fk_course_plan_id_teaching_plan'), 'course', 'teaching_plan', ['plan_id'], ['id'],
                          ondelete='SET NULL')
    op.create_table('plan_section',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('plan_id', sa.UUID(), nullable=False),
        sa.Column('title', sa.String(120), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['plan_id'], ['teaching_plan.id'], name=op.f('fk_plan_section_plan_id_teaching_plan'),
                                ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_plan_section')),
        sa.UniqueConstraint('plan_id', 'title', name='uq_plan_section_title'),
    )
    op.create_index(op.f('ix_plan_section_plan_id'), 'plan_section', ['plan_id'])
    op.create_table('plan_chapter',
        sa.Column('plan_id', sa.UUID(), nullable=False),
        sa.Column('pack_id', sa.UUID(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('section_id', sa.UUID()),
        sa.ForeignKeyConstraint(['plan_id'], ['teaching_plan.id'], name=op.f('fk_plan_chapter_plan_id_teaching_plan'),
                                ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['pack_id'], ['chapter_pack.id'], name=op.f('fk_plan_chapter_pack_id_chapter_pack'),
                                ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['section_id'], ['plan_section.id'],
                                name=op.f('fk_plan_chapter_section_id_plan_section'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('plan_id', 'pack_id', name=op.f('pk_plan_chapter')),
    )

    # ---- reprise des données
    bind = op.get_bind()
    plans: dict[tuple, uuid.UUID] = {}
    courses = bind.execute(sa.text(
        "SELECT c.id, c.institution_id, g.school_year_id, g.level, c.discipline, c.teacher_id "
        "FROM course c LEFT JOIN student_group g ON g.id = c.group_id ORDER BY c.code")).all()
    for cid, inst, year, level, disc, owner in courses:
        key = (inst, year, level, disc, owner)
        if key not in plans:
            plans[key] = uuid.uuid4()
            bind.execute(sa.text("INSERT INTO teaching_plan (id, institution_id, school_year_id, level, discipline, "
                                 "owner_id) VALUES (:id, :i, :y, :l, :d, :o)"),
                         {"id": plans[key], "i": inst, "y": year, "l": level, "d": disc, "o": owner})
        bind.execute(sa.text("UPDATE course SET plan_id = :p WHERE id = :c"), {"p": plans[key], "c": cid})
    # sous-dossiers : fusion par nom dans la progression
    section_map: dict[uuid.UUID, uuid.UUID] = {}
    by_title: dict[tuple, uuid.UUID] = {}
    for sid, cid, title, pos in bind.execute(sa.text(
            "SELECT s.id, s.course_id, s.title, s.position FROM course_section s ORDER BY s.position")).all():
        plan = bind.execute(sa.text("SELECT plan_id FROM course WHERE id = :c"), {"c": cid}).scalar()
        k = (plan, title.lower())
        if k not in by_title:
            by_title[k] = uuid.uuid4()
            bind.execute(sa.text("INSERT INTO plan_section (id, plan_id, title, position) VALUES (:id, :p, :t, :n)"),
                         {"id": by_title[k], "p": plan, "t": title, "n": pos})
        section_map[sid] = by_title[k]
    # chapitres : ordre et sous-dossier du premier cours de la progression qui les contient
    for cid, pack, pos, sid in bind.execute(sa.text(
            "SELECT cp.course_id, cp.pack_id, cp.position, cp.section_id FROM course_pack cp "
            "JOIN course c ON c.id = cp.course_id ORDER BY c.code, cp.position")).all():
        plan = bind.execute(sa.text("SELECT plan_id FROM course WHERE id = :c"), {"c": cid}).scalar()
        bind.execute(sa.text("INSERT INTO plan_chapter (plan_id, pack_id, position, section_id) "
                             "VALUES (:p, :k, :n, :s) ON CONFLICT DO NOTHING"),
                     {"p": plan, "k": pack, "n": pos, "s": section_map.get(sid)})

    op.drop_constraint('fk_course_pack_section_id_course_section', 'course_pack', type_='foreignkey')
    op.drop_column('course_pack', 'section_id')
    op.drop_column('course_pack', 'position')
    op.drop_index(op.f('ix_course_section_course_id'), 'course_section')
    op.drop_table('course_section')


def downgrade() -> None:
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
    op.add_column('course_pack', sa.Column('position', sa.Integer(), server_default='0', nullable=False))
    op.add_column('course_pack', sa.Column('section_id', sa.UUID()))
    op.create_foreign_key(op.f('fk_course_pack_section_id_course_section'), 'course_pack', 'course_section',
                          ['section_id'], ['id'], ondelete='RESTRICT')
    bind = op.get_bind()
    # chaque classe reçoit une copie des sous-dossiers de sa progression, et l'ordre de ses chapitres
    for cid, plan in bind.execute(sa.text("SELECT id, plan_id FROM course WHERE plan_id IS NOT NULL")).all():
        copy: dict[uuid.UUID, uuid.UUID] = {}
        for sid, title, pos in bind.execute(sa.text(
                "SELECT id, title, position FROM plan_section WHERE plan_id = :p"), {"p": plan}).all():
            copy[sid] = uuid.uuid4()
            bind.execute(sa.text("INSERT INTO course_section (id, course_id, title, position) "
                                 "VALUES (:id, :c, :t, :n)"), {"id": copy[sid], "c": cid, "t": title, "n": pos})
        for pack, pos, sid in bind.execute(sa.text(
                "SELECT pack_id, position, section_id FROM plan_chapter WHERE plan_id = :p"), {"p": plan}).all():
            bind.execute(sa.text("UPDATE course_pack SET position = :n, section_id = :s "
                                 "WHERE course_id = :c AND pack_id = :k"),
                         {"n": pos, "s": copy.get(sid), "c": cid, "k": pack})
    op.drop_table('plan_chapter')
    op.drop_index(op.f('ix_plan_section_plan_id'), 'plan_section')
    op.drop_table('plan_section')
    op.drop_constraint(op.f('fk_course_plan_id_teaching_plan'), 'course', type_='foreignkey')
    op.drop_column('course', 'plan_id')
    op.drop_table('teaching_plan')
