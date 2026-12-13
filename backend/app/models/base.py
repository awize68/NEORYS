from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, MetaData, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

VALIDATION_STATUSES = ("proposed", "validated", "to_review", "rejected")
PROVENANCE_TYPES = ("document", "teacher", "rule", "ai", "student_response", "import")


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)
    type_annotation_map = {dict[str, Any]: JSONB, uuid.UUID: UUID(as_uuid=True)}


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def fk(target: str, *, nullable: bool = False, ondelete: str | None = "CASCADE", index: bool = True):
    return mapped_column(ForeignKey(target, ondelete=ondelete), nullable=nullable, index=index)


def enum_check(column: str, values: tuple[str, ...], name: str | None = None) -> CheckConstraint:
    """Énumération portée par une contrainte CHECK (plus simple à faire évoluer qu'un type ENUM)."""
    vals = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({vals})", name=name or f"{column}_values")


class Timestamped:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PackContent(Timestamped):
    """Champs communs à tous les objets de contenu pédagogique (docs/02 §2)."""

    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer, default=1)
    provenance_type: Mapped[str] = mapped_column(String(32), default="teacher")
    provenance_ref: Mapped[str | None] = mapped_column(Text)
    provenance_detail: Mapped[dict[str, Any] | None]
    validation_status: Mapped[str] = mapped_column(String(16), default="proposed")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    @declared_attr
    def pack_id(cls) -> Mapped[uuid.UUID]:  # noqa: N805
        return mapped_column(ForeignKey("chapter_pack.id", ondelete="CASCADE"), index=True)

    @classmethod
    def content_constraints(cls, table: str):
        from sqlalchemy import UniqueConstraint

        return (
            UniqueConstraint("pack_id", "code", name=f"uq_{table}_pack_code"),
            enum_check("validation_status", VALIDATION_STATUSES),
            enum_check("provenance_type", PROVENANCE_TYPES),
        )
