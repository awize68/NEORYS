"""Vérification d'une construction d'élève, et construction de référence montrée pas à pas."""

from __future__ import annotations

from typing import Any

from app.figures.geometry import FigureError, Shape, evaluate, on, read_student, same, shape_out
from app.figures.schema import FigureSpec


def reference(spec: FigureSpec) -> dict[str, Shape]:
    return evaluate(spec.construction, evaluate(spec.given))


def check_spec(spec: FigureSpec, where: str) -> list[str]:
    """Erreurs de rédaction d'une figure : la construction de référence se rejoue, la réponse et les erreurs
    types en font partie, une erreur type ne donne pas la bonne réponse."""
    errors: list[str] = []
    try:
        ref = reference(spec)
    except (FigureError, KeyError) as exc:
        return [f"{where} : figure — {exc}"]
    ids = [o.id for o in spec.given + spec.construction]
    if len(ids) != len(set(ids)):
        errors.append(f"{where} : figure — identifiants dupliqués")
    for a in spec.answer:
        if a not in ref:
            errors.append(f"{where} : figure — réponse {a} absente de la construction")
    for t in spec.tools:
        from app.figures.schema import TOOLS

        if t not in TOOLS:
            errors.append(f"{where} : figure — outil inconnu {t}")
    for mk in spec.mistakes:
        try:
            env = evaluate(mk.construction, ref)
        except (FigureError, KeyError) as exc:
            errors.append(f"{where} : figure — erreur type {mk.misconception} : {exc}")
            continue
        if mk.match not in env:
            errors.append(f"{where} : figure — erreur type {mk.misconception} : objet {mk.match} inconnu")
        elif mk.relation == "same" and any(same(env[mk.match], ref[a], spec.tolerance) for a in spec.answer):
            errors.append(f"{where} : figure — l'erreur type {mk.misconception} donne la bonne réponse")
    return errors


def analyze(spec: FigureSpec, figure: dict[str, Any] | None) -> dict[str, Any]:
    """Résultat déterministe : objets attendus trouvés, erreur type reconnue."""
    student = read_student(figure)
    ref = reference(spec)
    tol = spec.tolerance
    found = {a: any(same(s, ref[a], tol) for s in student) for a in spec.answer}
    misconception = None
    if not all(found.values()):
        for mk in spec.mistakes:
            target = evaluate(mk.construction, ref)[mk.match]
            hit = [s for s in student if (same(s, target, tol) if mk.relation == "same" else on(s, target, tol))]
            # « sur » un objet fautif ne compte pas si c'est la bonne réponse ou un objet donné
            hit = [s for s in hit if not any(same(s, ref[a], tol) for a in spec.answer)
                   and not any(same(s, ref[g.id], tol) for g in spec.given)]
            if hit:
                misconception = mk.misconception
                break
    return {"empty": not student, "found": found, "correct": bool(student) and all(found.values()),
            "count": sum(found.values()), "total": len(found), "misconception": misconception}


def next_step(spec: FigureSpec, figure: dict[str, Any] | None) -> dict[str, Any] | None:
    """Première étape de la construction de référence que la figure de l'élève ne contient pas encore."""
    student = read_student(figure)
    ref = reference(spec)
    for o in spec.construction:
        if o.hidden or not o.say:
            continue
        if not any(same(s, ref[o.id], spec.tolerance) for s in student):
            return {"id": o.id, "say": o.say}
    return None


def replay(spec: FigureSpec) -> dict[str, Any]:
    """Construction montrée pas à pas : plateau, objets donnés, puis une étape par objet dessiné."""
    given = evaluate(spec.given)
    env = evaluate(spec.construction, given)
    steps = [{"say": o.say, "object": shape_out(o, env[o.id])} for o in spec.construction if not o.hidden]
    return {"board": spec.board.model_dump(), "given": [shape_out(o, given[o.id]) for o in spec.given if not o.hidden],
            "steps": steps}
