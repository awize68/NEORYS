"""Langue d'un texte de cours (lot S3) : arabe, anglais ou français.

Sert à faire produire l'IA et le tuteur dans la langue où l'enseignant a écrit son cours, sans réglage :
un cours téléversé en arabe donne des propositions, des capsules et un accompagnement en arabe.
Heuristique volontairement simple (aucune dépendance) : écriture arabe, sinon mots-outils anglais ou français.
"""
from __future__ import annotations

import re

_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
_FR = frozenset("le la les des une est et du que qui dans pour sur avec au aux ce cette sont pas ne on il elle "
                "un se par en".split())
_EN = frozenset("the and is of to in that are for with on this it be by an as not or from which you your".split())


def detect_language(text: str | None, default: str = "fr") -> str:
    """Code de langue (« ar », « en », « fr ») du texte ; `default` si rien ne permet de trancher."""
    if not text:
        return default
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return default
    arabic = sum(1 for c in letters if "\u0600" <= c <= "\u06ff" or "\u0750" <= c <= "\u077f")
    if arabic / len(letters) >= 0.3:
        return "ar"
    words = [w.lower() for w in _WORD.findall(text)]
    fr = sum(1 for w in words if w in _FR) + sum(1 for c in text if c in "éèêàùçôîâ") / 3
    en = sum(1 for w in words if w in _EN)
    if en > fr and en >= 2:
        return "en"
    if fr >= 1:
        return "fr"
    return default


LANGUAGE_NAME_FR = {"fr": "français", "en": "anglais", "ar": "arabe"}


_CHAPTER_CACHE: dict[tuple[str, str], str] = {}


def chapter_language(pack) -> str:
    """Langue du contenu d'un chapitre : celle de ses textes (titre, énoncés, indices), sinon celle déclarée par
    le pack (`manifest.locale`). Le tuteur accompagne l'élève dans cette langue."""
    key = (pack.manifest.id, str(pack.manifest.version))
    if key not in _CHAPTER_CACHE:
        declared = (pack.manifest.locale or "fr")[:2]
        parts = [pack.manifest.title, *(a.statement for a in list(pack.activities.values())[:20]),
                 *(h.nudge for h in list(pack.hints.values())[:20])]
        _CHAPTER_CACHE[key] = detect_language(" ".join(p for p in parts if p), default=declared)
    return _CHAPTER_CACHE[key]
