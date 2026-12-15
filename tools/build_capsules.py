"""Vérifie les briques de capsule et construit la page de démonstration.

    python tools/build_capsules.py           # vérifie data/capsules/*.json
    python tools/build_capsules.py --write   # vérifie puis écrit capsules/demo.html

Une brique est la seule entrée d'une capsule : le lecteur (capsules/lecteur.html)
la transforme en parcours en six étapes, quelle que soit la matière.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRIQUES = ROOT / "data" / "capsules"
LECTEUR = ROOT / "capsules" / "lecteur.html"
SORTIE = ROOT / "capsules" / "demo.html"

CHAMPS = [
    "slug", "id_besoin", "statut", "niveau", "matiere", "chapitre", "besoin", "titre",
    "diagnostic", "objectif", "duree_min", "erreurs", "situation", "methode",
    "demonstration", "activites", "quiz", "retenir", "seuils", "revision_jours",
]
GESTES = {"trier", "ordonner", "reperer", "completer", "associer"}
STATUTS = {"propose", "valide", "a_reviser", "rejete"}
ORDRE = ["maths", "francais", "histoire", "svt", "anglais"]


def verifier(b: dict) -> list[str]:
    pb: list[str] = []
    for c in CHAMPS:
        if c not in b:
            pb.append(f"champ manquant : {c}")
    if pb:
        return pb
    if b["statut"] not in STATUTS:
        pb.append(f"statut inconnu : {b['statut']}")
    tags = set(b["erreurs"])

    def tag(t: str | None, ou: str) -> None:
        if t and t not in tags:
            pb.append(f"{ou} : erreur type « {t} » absente de « erreurs »")

    s = b["situation"]
    if sum(bool(c.get("correct")) for c in s["choix"]) != 1:
        pb.append("situation : il faut exactement un choix correct")
    for c in s["choix"]:
        tag(c.get("err"), "situation")
        if not c.get("correct") and not c.get("err"):
            pb.append(f"situation : le choix faux « {c['nom']} » n'a pas d'erreur type")

    for i, e in enumerate(b["demonstration"]["etapes"], 1):
        p = e.get("prevoir")
        if p and sum(bool(o.get("ok")) for o in p["options"]) != 1:
            pb.append(f"démonstration, étape {i} : la prévision doit avoir une seule bonne option")

    for i, a in enumerate(b["activites"], 1):
        ou = f"activité {i} ({a.get('type')})"
        if a.get("type") not in GESTES:
            pb.append(f"{ou} : geste inconnu")
            continue
        tag(a.get("err"), ou)
        if a["type"] == "trier":
            cats = {c["id"] for c in a["categories"]}
            for e in a["elements"]:
                if e["cat"] not in cats:
                    pb.append(f"{ou} : « {e['t']} » range dans une case inexistante")
                tag(e.get("err"), ou)
        elif a["type"] == "ordonner":
            if len(a["elements"]) < 3:
                pb.append(f"{ou} : au moins trois éléments")
        elif a["type"] == "reperer":
            for it in a["items"]:
                if len(re.findall(r"\[\[.+?\]\]", it["texte"])) != 1:
                    pb.append(f"{ou} : « {it['texte']} » doit avoir exactement une cible [[…]]")
                for t in re.findall(r"<<.+?\|(.+?)>>", it["texte"]):
                    tag(t, ou)
        elif a["type"] == "completer":
            for it in a["items"]:
                if sum(bool(o.get("ok")) for o in it["options"]) != 1:
                    pb.append(f"{ou} : « {it['avant']} … » doit avoir une seule bonne option")
                for o in it["options"]:
                    tag(o.get("err"), ou)
        elif a["type"] == "associer":
            if len(a["paires"]) < 3:
                pb.append(f"{ou} : au moins trois paires")

    for i, q in enumerate(b["quiz"], 1):
        if sum(bool(o.get("ok")) for o in q["options"]) != 1:
            pb.append(f"quiz {i} : il faut exactement une bonne réponse")
        for o in q["options"]:
            if not o.get("ok"):
                if not o.get("err"):
                    pb.append(f"quiz {i} : la réponse fausse « {o['t']} » n'a pas d'erreur type")
                tag(o.get("err"), f"quiz {i}")
        if not q.get("expl"):
            pb.append(f"quiz {i} : explication manquante")
    if len(b["quiz"]) < 3:
        pb.append("quiz : au moins trois questions")

    se = b["seuils"]
    if not 0 < se["consolidation"] < se["valide"] <= 1:
        pb.append("seuils : il faut 0 < consolidation < valide ≤ 1")
    for d in ("valide", "consolidation", "remediation"):
        if d not in b["revision_jours"]:
            pb.append(f"revision_jours : « {d} » manquant")
    return pb


def charger() -> list[dict]:
    briques = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(BRIQUES.glob("*.json"))]
    briques.sort(key=lambda b: ORDRE.index(b["slug"]) if b.get("slug") in ORDRE else len(ORDRE))
    return briques


def main() -> int:
    briques = charger()
    erreurs = 0
    slugs = set()
    for b in briques:
        pb = verifier(b)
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
        page = LECTEUR.read_text(encoding="utf-8").replace("__BRIQUES__", data)
        SORTIE.write_text(page, encoding="utf-8")
        print(f"Écrit : {SORTIE.relative_to(ROOT)} ({len(briques)} capsules)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
