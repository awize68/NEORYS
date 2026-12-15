"""Vérifie les briques de capsule et construit la page de démonstration.

    python tools/build_capsules.py           # vérifie data/capsules/*.json
    python tools/build_capsules.py --write   # vérifie puis écrit capsules/demo.html

Une brique est la seule entrée d'une capsule : le lecteur (frontend/public/capsules/lecteur.html) la transforme
en parcours en six étapes, quelle que soit la matière. La vérification est celle de l'application
(backend/app/core/capsules.py) : structure, et calculs contrôlés par SymPy en mathématiques.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.capsules import verify  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BRIQUES = ROOT / "data" / "capsules"
LECTEUR = ROOT / "frontend" / "public" / "capsules" / "lecteur.html"
SORTIE = ROOT / "capsules" / "demo.html"

ORDRE = ["inequations", "maths", "francais", "histoire", "svt", "anglais"]


def charger() -> list[dict]:
    briques = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(BRIQUES.glob("*.json"))]
    briques.sort(key=lambda b: ORDRE.index(b["slug"]) if b.get("slug") in ORDRE else len(ORDRE))
    return briques


def main() -> int:
    briques = charger()
    erreurs = 0
    slugs = set()
    for b in briques:
        pb = verify(b)
        if b.get("slug") in slugs:
            pb.append("slug en double")
        slugs.add(b.get("slug"))
        print(f"{'OK ' if not pb else 'ÉCHEC'} {b.get('matiere')} · {b.get('besoin')}")
        for p in pb:
            print(f"    - {p}")
        erreurs += len(pb)
    if erreurs:
        print(f"{erreurs} problème(s).")
        return 1
    if "--write" in sys.argv:
        data = json.dumps(briques, ensure_ascii=False).replace("</", "<\\/")
        page = LECTEUR.read_text(encoding="utf-8").replace("__BRIQUES__", data, 1)
        SORTIE.write_text(page, encoding="utf-8")
        print(f"Écrit : {SORTIE.relative_to(ROOT)} ({len(briques)} capsules)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
