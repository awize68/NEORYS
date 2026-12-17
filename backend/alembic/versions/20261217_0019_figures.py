"""Fenêtre « Figure » : la figure construite par l'élève est une réponse (trace immuable, comme les lignes).

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-17 10:00:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = '0019'
down_revision: str | None = '0018'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_CHECKS = [  # (table, constraint, column, avant, après)
    ("activity", "type", ("equation", "inequation", "identification", "verification", "true_false", "problem",
                          "number_line"), ("construction",)),
    ("activity", "input_mode", ("steps", "final", "form"), ("figure",)),
    ("misconception_detector", "type", ("step_mutation", "answer_signature", "notation", "context"), ("figure",)),
]


def _values(vals) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    for table, col, before, extra in _CHECKS:
        op.drop_constraint(op.f(f"ck_{table}_{col}_values"), table, type_="check")
        op.create_check_constraint(f"{col}_values", table, f"{col} IN ({_values(before + extra)})")
    op.add_column("learning_event", sa.Column("figure_answer", postgresql.JSONB(), nullable=True))
    op.drop_constraint(op.f("ck_learning_event_input_mode_values"), "learning_event", type_="check")
    op.create_check_constraint("input_mode_values", "learning_event", "input_mode IN ('steps', 'final', 'form', 'figure')")


def downgrade() -> None:
    for table, col, before, _ in _CHECKS:
        op.drop_constraint(op.f(f"ck_{table}_{col}_values"), table, type_="check")
        op.create_check_constraint(f"{col}_values", table, f"{col} IN ({_values(before)})")
    op.drop_constraint(op.f("ck_learning_event_input_mode_values"), "learning_event", type_="check")
    op.execute("DELETE FROM learning_event WHERE input_mode = 'figure'")
    op.create_check_constraint("input_mode_values", "learning_event", "input_mode IN ('steps', 'final', 'form')")
    op.drop_column("learning_event", "figure_answer")
