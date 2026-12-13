#!/usr/bin/env python3
"""Génère les documents du corpus de test (data/corpus/*/documents).

Les documents imitent des supports réels d'enseignants de 3e (styles et formats variés).
Ils sont versionnés : ce script sert à les régénérer après une modification du contenu.
La vérité terrain (verite-terrain/*.yaml) est écrite à la main et vérifiée par check_corpus.py.

Usage : python tools/corpus/build_corpus.py
Dépendances : tools/corpus/requirements.txt, LibreOffice (soffice) pour les exports PDF.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import docs_equations  # noqa: E402
import docs_fonctions  # noqa: E402
from _common import ROOT  # noqa: E402


def main() -> None:
    files = docs_equations.build() + docs_fonctions.build()
    for f in files:
        print(f"{f.stat().st_size / 1024:8.1f} Ko  {f.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
