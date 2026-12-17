"""Textes produits par le serveur, dans la langue de la personne (lot S3, partie 2).

La langue de la requête est posée par un middleware (en-tête `Accept-Language` envoyé par l'interface, qui
porte la langue choisie par la personne) ; hors requête (CLI, tâches de nuit, tests), c'est le français.

- `tr("cle", n=3)` remplace {n} ; avec `count=`, la clé `cle_one` / `cle_other` est préférée.
- Une langue peut être partielle : une clé absente retombe sur l'anglais, puis sur le français.
- Les textes du contenu (énoncés, indices du pack, règles) restent dans la langue du chapitre : seuls les
  textes fabriqués par le code passent par ici.
- Les textes enregistrés (justification d'une décision du tuteur, indice d'une trace) gardent la langue du
  moment où ils ont été écrits : une trace ne se réécrit pas.
"""
from __future__ import annotations

import contextvars
from contextlib import contextmanager
from typing import Any

from app.i18n.catalog import CATALOG
from app.i18n.locales import SUPPORTED

DEFAULT = "fr"
_ui: contextvars.ContextVar[str] = contextvars.ContextVar("neorys_ui_locale", default=DEFAULT)


def parse_accept_language(header: str | None) -> str:
    """Première langue prise en charge de l'en-tête (« ar », « en-GB,en;q=0.8 »...), sinon le français."""
    for part in (header or "").split(","):
        code = part.split(";")[0].strip().lower()[:2]
        if code in SUPPORTED:
            return code
    return DEFAULT


def set_ui_locale(locale: str | None) -> contextvars.Token:
    return _ui.set(locale if locale in SUPPORTED else DEFAULT)


def ui_locale() -> str:
    return _ui.get()


@contextmanager
def ui_language(locale: str | None):
    token = set_ui_locale(locale)
    try:
        yield
    finally:
        _ui.reset(token)


def _lookup(locale: str, key: str) -> str | None:
    row = CATALOG.get(key)
    if row is None:
        return None
    idx = {"fr": 0, "en": 1, "ar": 2}.get(locale, 1)
    for i in (idx, 1, 0):
        if i < len(row) and row[i]:
            return row[i]
    return None


def tr(key: str, count: int | None = None, **values: Any) -> str:
    """Texte de `key` dans la langue de la requête ; {nom} est remplacé par values[nom]."""
    loc = _ui.get()
    text = None
    if count is not None:
        text = _lookup(loc, f"{key}_{'one' if count == 1 else 'other'}")
        values.setdefault("count", count)
    if text is None:
        text = _lookup(loc, key)
    if text is None:
        return key
    if values:
        try:
            return text.format(**values)
        except (KeyError, IndexError, ValueError):
            return text
    return text
