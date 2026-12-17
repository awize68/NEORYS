"""Nombres selon la langue (lot S3 ; document de référence v1.3, section 20).

Les moteurs de domaine lisent des nombres saisis par des élèves de tous pays. Cette couche ramène une saisie
à l'écriture « machine » (chiffres ASCII, point décimal, sans séparateur de milliers) AVANT l'analyse :
  - chiffres de toute écriture (arabe oriental, persan, devanagari, bengali...) → 0-9 (Unicode, catégorie Nd) ;
  - séparateur décimal arabe « ٫ » → « . » ; séparateur de milliers arabe « ٬ » et espaces insécables supprimés ;
  - langues à virgule décimale (fr, es, pt, de...) : « 2,5 » = 2.5, l'espace entre groupes de 3 chiffres est un
    séparateur de milliers (« 1 500 ») ;
  - langues à point décimal (en, zh, hi...) : « 1,500 » = 1500 ; une virgule suivie de 1, 2 ou 4 chiffres et plus
    reste lue comme une virgule décimale (saisie tolérante) ;
  - dans toutes les langues, le point reste accepté comme séparateur décimal.
La langue active est celle du chapitre (`pack.manifest.locale`), posée par `use_locale` avant l'analyse.
Elle ne dépend jamais du pays : un chapitre en anglais lu au Maroc suit les règles de l'anglais.
"""
from __future__ import annotations

import contextvars
import re
import unicodedata

DEFAULT_LOCALE = "fr"
# Langues dont le séparateur décimal usuel est le point (CLDR). Les autres utilisent la virgule.
DOT_DECIMAL = frozenset({"en", "zh", "ja", "ko", "hi", "bn", "th", "he", "ms", "fil", "tl", "ur", "ta", "te",
                         "my", "km", "lo", "ne", "si", "sw", "yo", "ig", "ha", "zu", "am", "ga", "mt"})

_locale: contextvars.ContextVar[str] = contextvars.ContextVar("neorys_number_locale", default=DEFAULT_LOCALE)

_SPACES = "   "
_AR_DECIMAL, _AR_GROUP = "٫", "٬"


def language(locale: str | None) -> str:
    """« fr-FR » → « fr » ; « ar_MA » → « ar »."""
    return (locale or DEFAULT_LOCALE).replace("_", "-").split("-")[0].lower()


def decimal_separator(locale: str | None) -> str:
    return "." if language(locale) in DOT_DECIMAL else ","


def use_locale(locale: str | None) -> None:
    """Langue des nombres pour l'analyse en cours (contexte de la requête ou du traitement)."""
    _locale.set(language(locale))


def current_locale() -> str:
    return _locale.get()


def _ascii_digits(s: str) -> str:
    if s.isascii():
        return s
    out = []
    for ch in s:
        if not ch.isascii() and unicodedata.category(ch) == "Nd":
            out.append(str(unicodedata.decimal(ch)))
        else:
            out.append(ch)
    return "".join(out)


_GROUP_SPACE = re.compile(rf"(?<=\d)[{_SPACES}](?=\d{{3}}(?!\d))")
_GROUP_PLAIN_SPACE = re.compile(r"(?<=\d) (?=\d{3}(?!\d))")
_GROUP_COMMA = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
_DECIMAL_COMMA = re.compile(r"(?<=\d),(?=\d)")


def to_machine(s: str, locale: str | None = None) -> str:
    """Saisie d'un élève → nombres en écriture machine, le reste du texte inchangé."""
    lang = language(locale) if locale else current_locale()
    s = _ascii_digits(str(s)).replace(_AR_DECIMAL, ".").replace(_AR_GROUP, "")
    s = _GROUP_SPACE.sub("", s)
    if lang in DOT_DECIMAL:
        # « 1,500 » et « 12,345,678 » : séparateurs de milliers.
        prev = None
        while prev != s:
            prev, s = s, _GROUP_COMMA.sub("", s)
    else:
        s = _GROUP_PLAIN_SPACE.sub("", s)
    return _DECIMAL_COMMA.sub(".", s)


def format_number(value: float | int | str, locale: str | None = None) -> str:
    """Écriture machine → écriture de la langue (séparateur décimal seulement ; les chiffres restent latins)."""
    text = str(value)
    if decimal_separator(locale or current_locale()) == ",":
        return re.sub(r"(?<=\d)\.(?=\d)", ",", text)
    return text
