"""Espace Vie de classe : absences et retards (appel, justification par les parents, décision de la vie scolaire).

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-18 21:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_RLS = {"attendance_call": "institution_id", "attendance_record": "institution_id"}
OLD_KINDS = "'grade.published', 'account.created', 'remediation.done', 'info'"
NEW_KINDS = OLD_KINDS + ", 'attendance.absent', 'attendance.late', 'attendance.corrected', 'attendance.reviewed'"


def upgrade() -> None:
    op.create_table(
        "attendance_call",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("institution_id", sa.UUID(), nullable=False),
        sa.Column("course_id", sa.UUID(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("slot", sa.String(length=5), nullable=False),
        sa.Column("taken_by", sa.UUID(), nullable=True),
        sa.Column("taken_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["course_id"], ["course.id"], name=op.f("fk_attendance_call_course_id_course"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["institution_id"],
            ["institution.id"],
            name=op.f("fk_attendance_call_institution_id_institution"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["taken_by"], ["app_user.id"], name=op.f("fk_attendance_call_taken_by_app_user"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_attendance_call")),
        sa.UniqueConstraint("course_id", "day", "slot", name="uq_attendance_call_course_day_slot"),
    )
    op.create_index(op.f("ix_attendance_call_course_id"), "attendance_call", ["course_id"], unique=False)
    op.create_index(op.f("ix_attendance_call_institution_id"), "attendance_call", ["institution_id"], unique=False)
    op.create_table(
        "attendance_record",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("institution_id", sa.UUID(), nullable=False),
        sa.Column("call_id", sa.UUID(), nullable=False),
        sa.Column("student_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("late_minutes", sa.Integer(), nullable=True),
        sa.Column("notified_status", sa.String(length=8), nullable=True),
        sa.Column("sms_status", sa.String(length=8), nullable=False),
        sa.Column("justification", sa.String(length=8), nullable=False),
        sa.Column("reason", sa.String(length=16), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("justified_by", sa.UUID(), nullable=True),
        sa.Column("justified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.UUID(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "justification IN ('none', 'pending', 'accepted', 'refused')",
            name=op.f("ck_attendance_record_justification_values"),
        ),
        sa.CheckConstraint(
            "sms_status IN ('none', 'sent', 'failed', 'skipped')", name=op.f("ck_attendance_record_sms_status_values")
        ),
        sa.CheckConstraint("status IN ('present', 'absent', 'late')", name=op.f("ck_attendance_record_status_values")),
        sa.ForeignKeyConstraint(
            ["call_id"],
            ["attendance_call.id"],
            name=op.f("fk_attendance_record_call_id_attendance_call"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id"],
            ["institution.id"],
            name=op.f("fk_attendance_record_institution_id_institution"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["justified_by"],
            ["app_user.id"],
            name=op.f("fk_attendance_record_justified_by_app_user"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["app_user.id"],
            name=op.f("fk_attendance_record_reviewed_by_app_user"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["student_id"], ["app_user.id"], name=op.f("fk_attendance_record_student_id_app_user"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_attendance_record")),
        sa.UniqueConstraint("call_id", "student_id", name="uq_attendance_record_call_student"),
    )
    op.create_index(op.f("ix_attendance_record_call_id"), "attendance_record", ["call_id"], unique=False)
    op.create_index(op.f("ix_attendance_record_institution_id"), "attendance_record", ["institution_id"], unique=False)
    op.create_index(op.f("ix_attendance_record_student_id"), "attendance_record", ["student_id"], unique=False)
    for table, col in NEW_RLS.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} USING (neorys_scope_allows({col})) "
            f"WITH CHECK (neorys_scope_allows({col}))"
        )
    op.drop_constraint(op.f("ck_notification_kind_values"), "notification", type_="check")
    op.create_check_constraint(op.f("ck_notification_kind_values"), "notification", f"kind IN ({NEW_KINDS})")


def downgrade() -> None:
    op.execute("DELETE FROM notification WHERE kind LIKE 'attendance.%'")
    op.drop_constraint(op.f("ck_notification_kind_values"), "notification", type_="check")
    op.create_check_constraint(op.f("ck_notification_kind_values"), "notification", f"kind IN ({OLD_KINDS})")
    for table in NEW_RLS:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
    op.drop_table("attendance_record")
    op.drop_table("attendance_call")
