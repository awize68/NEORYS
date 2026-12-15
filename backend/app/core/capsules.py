"""Capsules interactives : vérification d'une brique par le code (docs/10-capsules-interactives.md).

Une brique est la seule entrée d'une capsule : le lecteur (frontend/public/capsules/lecteur.html) en fait un
parcours en six étapes, quelle que soit la matière. Rien n'est montré à un élève sans avoir passé `verify` :
cohérence de la structure (une seule bonne réponse, erreurs types déclarées…) et, en mathématiques, exactitude
des calculs affichés (chaque ligne de la démonstration vaut la précédente, « Combien vaut … ? » a la bonne
réponse), contrôlée par SymPy.

Ce module ne dépend ni de la base ni du LLM.
"""
from __future__ import annotations

import re
from typing import Any

GESTES = ("trier", "ordonner", "reperer", "completer", "associer")
STATUTS = ("propose", "valide", "a_reviser", "rejete")
CHAMPS = ("id_besoin", "niveau", "matiere", "chapitre", "besoin", "titre", "diagnostic", "objectif", "duree_min",
          "erreurs", "situation", "methode", "demonstration", "activites", "quiz", "retenir", "seuils",
          "revision_jours")
DECISIONS = ("valide", "consolidation", "remediation")


def verify(b: dict[str, Any]) -> list[str]:
    """Problèmes de la brique (liste vide : elle peut être relue par l'enseignant)."""
    pb: list[str] = [f"champ manquant : {c}" for c in CHAMPS if c not in b]
    if pb:
        return pb
    tags = set(b["erreurs"] or {})

    def tag(t: str | None, ou: str) -> None:
        if t and t not in tags:
            pb.append(f"{ou} : erreur type « {t} » absente de « erreurs »")

    s = b["situation"]
    choix = s.get("choix") or []
    if len(choix) < 2 or sum(bool(c.get("correct")) for c in choix) != 1:
        pb.append("situation : il faut au moins deux choix, dont exactement un correct")
    for c in choix:
        tag(c.get("err"), "situation")
        if not c.get("correct") and not c.get("err"):
            pb.append(f"situation : le choix faux « {c.get('nom')} » n'a pas d'erreur type")

    if len(b["methode"].get("regles") or []) < 2:
        pb.append("méthode : au moins deux règles")
    etapes = b["demonstration"].get("etapes") or []
    if len(etapes) < 2:
        pb.append("démonstration : au moins deux étapes")
    for i, e in enumerate(etapes, 1):
        p = e.get("prevoir")
        if p and sum(bool(o.get("ok")) for o in p.get("options") or []) != 1:
            pb.append(f"démonstration, étape {i} : la prévision doit avoir une seule bonne option")

    if not b["activites"]:
        pb.append("activités : au moins une")
    for i, a in enumerate(b["activites"], 1):
        ou = f"activité {i} ({a.get('type')})"
        if a.get("type") not in GESTES:
            pb.append(f"{ou} : geste inconnu")
            continue
        tag(a.get("err"), ou)
        if a["type"] == "trier":
            cats = {c["id"] for c in a.get("categories") or []}
            if len(cats) < 2:
                pb.append(f"{ou} : au moins deux cases")
            if len(a.get("elements") or []) < 3:
                pb.append(f"{ou} : au moins trois étiquettes")
            for e in a.get("elements") or []:
                if e.get("cat") not in cats:
                    pb.append(f"{ou} : « {e.get('t')} » range dans une case inexistante")
                tag(e.get("err"), ou)
        elif a["type"] == "ordonner":
            els = a.get("elements") or []
            if len(els) < 3 or len(set(els)) != len(els):
                pb.append(f"{ou} : au moins trois éléments, tous différents")
        elif a["type"] == "reperer":
            for it in a.get("items") or []:
                if len(re.findall(r"\[\[.+?\]\]", it.get("texte", ""))) != 1:
                    pb.append(f"{ou} : « {it.get('texte')} » doit avoir exactement une cible [[…]]")
                for t in re.findall(r"<<.+?\|(.+?)>>", it.get("texte", "")):
                    tag(t, ou)
        elif a["type"] == "completer":
            if not a.get("items"):
                pb.append(f"{ou} : au moins une phrase")
            for it in a.get("items") or []:
                if sum(bool(o.get("ok")) for o in it.get("options") or []) != 1:
                    pb.append(f"{ou} : « {it.get('avant')} … » doit avoir une seule bonne option")
                for o in it.get("options") or []:
                    tag(o.get("err"), ou)
        elif a["type"] == "associer":
            paires = a.get("paires") or []
            if len(paires) < 3 or any(len(p) != 2 for p in paires):
                pb.append(f"{ou} : au moins trois paires de deux éléments")
            elif len({p[0] for p in paires}) != len(paires) or len({p[1] for p in paires}) != len(paires):
                pb.append(f"{ou} : chaque élément ne doit figurer qu'une fois")

    if len(b["quiz"]) < 3:
        pb.append("quiz : au moins trois questions")
    for i, q in enumerate(b["quiz"], 1):
        opts = q.get("options") or []
        if sum(bool(o.get("ok")) for o in opts) != 1:
            pb.append(f"quiz {i} : il faut exactement une bonne réponse")
        if len({o.get("t") for o in opts}) != len(opts):
            pb.append(f"quiz {i} : deux réponses identiques")
        for o in opts:
            if not o.get("ok"):
                if not o.get("err"):
                    pb.append(f"quiz {i} : la réponse fausse « {o.get('t')} » n'a pas d'erreur type")
                tag(o.get("err"), f"quiz {i}")
        if not q.get("expl"):
            pb.append(f"quiz {i} : explication manquante")

    se = b["seuils"]
    if not 0 < se.get("consolidation", 0) < se.get("valide", 0) <= 1:
        pb.append("seuils : il faut 0 < consolidation < valide ≤ 1")
    for d in DECISIONS:
        if d not in b["revision_jours"]:
            pb.append(f"revision_jours : « {d} » manquant")
    if str(b.get("matiere", "")).lower().startswith("math"):
        pb += check_arithmetic(b)
    return pb


# --------------------------------------------------------------------------- calculs (mathématiques)
_ARITH = re.compile(r"^[\d\s.,()+\-−×÷*/:]+$")


def _value(expr: str):
    """Valeur exacte d'une expression numérique écrite pour l'élève (« 5 + (8 − 2) × 3 »), sinon None."""
    from sympy import nsimplify
    from sympy.parsing.sympy_parser import parse_expr

    e = re.sub(r"\[\[|\]\]", "", expr).strip()
    e = re.sub(r"(?<=\d) (?=\d{3}\b)", "", e)  # « 25 750 » → 25750
    if not e or not _ARITH.match(e) or not re.search(r"\d", e):
        return None
    e = (e.replace("−", "-").replace("×", "*").replace("÷", "/").replace(":", "/")
         .replace(",", "."))
    try:
        return nsimplify(parse_expr(e, evaluate=True), rational=True)
    except Exception:  # noqa: BLE001 - toute expression illisible est simplement ignorée
        return None


def check_arithmetic(b: dict[str, Any]) -> list[str]:
    """Les calculs que la capsule montre comme justes le sont (SymPy)."""
    pb: list[str] = []
    prev = None
    for i, e in enumerate(b["demonstration"].get("etapes") or [], 1):
        line = (e.get("ligne") or "").strip()
        v = _value(line.lstrip("=").strip())
        if v is None:
            prev = None
            continue
        if prev is not None and line.startswith("=") and v != prev:
            pb.append(f"démonstration, étape {i} : « {line} » ne vaut pas la ligne précédente ({prev} ≠ {v})")
        prev = v
    for i, q in enumerate(b["quiz"], 1):
        m = re.match(r"\s*Combien vaut (.+?)\s*\?\s*$", q.get("q", ""))
        if not m or (v := _value(m.group(1))) is None:
            continue
        for o in q.get("options") or []:
            ov = _value(str(o.get("t", "")))
            if ov is None:
                continue
            if o.get("ok") and ov != v:
                pb.append(f"quiz {i} : la bonne réponse indiquée ({o['t']}) ne vaut pas {m.group(1)} = {v}")
            if not o.get("ok") and ov == v:
                pb.append(f"quiz {i} : la réponse « fausse » {o['t']} est en fait juste")
    return pb


# --------------------------------------------------------------------------- résultat renvoyé par le lecteur
def summarize_result(payload: dict[str, Any]) -> dict[str, Any]:
    """Ce que le moteur garde du message `capsule:resultat` (le reste est conservé tel quel, pour l'audit)."""
    quiz = payload.get("quiz") or {}
    return {"decision": payload.get("decision") if payload.get("decision") in DECISIONS else None,
            "score": int(quiz.get("score") or 0), "total": int(quiz.get("total") or 0),
            "certitudes_erronees": int(payload.get("certitudes_erronees") or 0),
            "demande_aide": bool(payload.get("demande_aide")),
            "erreurs_dominantes": [e.get("type") for e in payload.get("erreurs_dominantes") or []
                                   if isinstance(e, dict)][:5]}
