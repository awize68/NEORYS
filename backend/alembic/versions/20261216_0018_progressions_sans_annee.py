"""Progressions : l'année ne sépare plus les classes d'un même niveau.

Des classes du même niveau, du même enseignant et de la même matière, mais d'années différentes (classe créée avant
puis après l'ouverture d'une année), avaient chacune leur progression : un sous-dossier créé dans l'une n'apparaissait
pas dans l'autre. Les progressions concernées sont fusionnées dans la plus ancienne (sous-dossiers de même nom
fusionnés, chapitres ajoutés à la suite). Rien n'est supprimé du travail des élèves.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-16 20:00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = '0018'
down_revision: str | None = '0017'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    rows = bind.execute(sa.text(
        "SELECT id, institution_id, level, discipline, owner_id FROM teaching_plan ORDER BY created_at, id")).all()
    keep: dict[tuple, object] = {}
    for pid, inst, level, disc, owner in rows:
        key = (inst, level, disc, owner)
        if key not in keep:
            keep[key] = pid
            continue
        target = keep[key]
        q = lambda sql, **kw: bind.execute(sa.text(sql), kw)  # noqa: E731
        q("UPDATE course SET plan_id = :t WHERE plan_id = :p", t=target, p=pid)
        # sous-dossiers : fusion par nom
        last = q("SELECT COALESCE(MAX(position), -1) FROM plan_section WHERE plan_id = :t", t=target).scalar()
        for sid, title in q("SELECT id, title FROM plan_section WHERE plan_id = :p ORDER BY position", p=pid).all():
            same = q("SELECT id FROM plan_section WHERE plan_id = :t AND lower(title) = lower(:x)",
                     t=target, x=title).scalar()
            if same is None:
                last += 1
                q("UPDATE plan_section SET plan_id = :t, position = :n WHERE id = :s", t=target, n=last, s=sid)
            else:
                q("UPDATE plan_chapter SET section_id = :same WHERE section_id = :s", same=same, s=sid)
        # chapitres : ajoutés à la suite s'ils manquent
        lastc = q("SELECT COALESCE(MAX(position), -1) FROM plan_chapter WHERE plan_id = :t", t=target).scalar()
        for pack, sec in q("SELECT pack_id, section_id FROM plan_chapter WHERE plan_id = :p ORDER BY position",
                           p=pid).all():
            sec = q("SELECT id FROM plan_section WHERE id = :s AND plan_id = :t", s=sec, t=target).scalar() \
                if sec else None
            exists = q("SELECT 1 FROM plan_chapter WHERE plan_id = :t AND pack_id = :k", t=target, k=pack).scalar()
            if not exists:
                lastc += 1
                q("INSERT INTO plan_chapter (plan_id, pack_id, position, section_id) VALUES (:t, :k, :n, :s)",
                  t=target, k=pack, n=lastc, s=sec)
        q("DELETE FROM plan_chapter WHERE plan_id = :p", p=pid)
        q("DELETE FROM plan_section WHERE plan_id = :p", p=pid)
        q("DELETE FROM teaching_plan WHERE id = :p", p=pid)
    # Documents : chaque document sert toutes les classes de sa (nouvelle) progression.
    op.execute("""
        INSERT INTO resource_course (resource_id, course_id)
        SELECT DISTINCT rc.resource_id, c2.id FROM resource_course rc
        JOIN course c ON c.id = rc.course_id
        JOIN course c2 ON c2.plan_id = c.plan_id
        ON CONFLICT DO NOTHING
    """)


def downgrade() -> None:
    """Fusion non réversible (aucun changement de schéma) : les classes restent dans la progression commune."""
