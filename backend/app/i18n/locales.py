"""Langues d'interface (lot S3).

Ordre de choix : la langue enregistrée sur le compte, sinon le réglage `locale.ui` de l'établissement
(en cascade depuis le pays), sinon le français. Les langues proposées sont le réglage `locales.available`,
restreint aux langues dont l'interface dispose d'un dictionnaire (SUPPORTED).
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app import models as m
from app.tenancy import settings as st

SUPPORTED = ("fr", "en", "ar")
RTL = frozenset({"ar", "he", "fa", "ur"})


def user_locale(db: Session, user: m.User) -> tuple[str, list[str]]:
    """(langue retenue, langues proposées) pour cette personne."""
    values = st.resolve_all(db, user.institution_id, keys=["locale.ui", "locales.available"])
    ui = values["locale.ui"].value or "fr"
    available = [x for x in (values["locales.available"].value or []) if x in SUPPORTED]
    if ui in SUPPORTED and ui not in available:
        available.insert(0, ui)
    chosen = user.locale if user.locale in available else ui
    return chosen, available
