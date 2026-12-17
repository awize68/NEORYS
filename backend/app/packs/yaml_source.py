"""Lecture et validation d'un pack de chapitre depuis ses fichiers YAML."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from app.domain_engines import engine_for
from app.packs.schema import (
    Activity,
    Assessment,
    Competency,
    Concept,
    ConceptRelation,
    HintLadder,
    Intervention,
    MasteryPolicy,
    Method,
    Misconception,
    Pack,
    PackManifest,
    Prerequisite,
)


class PackInvalid(Exception):
    def __init__(self, errors: list[str]):
        super().__init__(f"{len(errors)} erreur(s) dans le pack :\n- " + "\n- ".join(errors))
        self.errors = errors


def _load(path: Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _with_defaults(raw: dict, key: str) -> list[dict]:
    """Applique le bloc `defaults` d'un fichier du pack à chacun de ses objets."""
    defaults = raw.get("defaults", {}) or {}
    return [{**defaults, **obj} for obj in raw.get(key, [])]


def read_pack_dir(pack_dir: Path | str) -> Pack:
    """Lit un pack. Lève PackInvalid si un fichier ne respecte pas le schéma."""
    pack_dir = Path(pack_dir)
    try:
        manifest = PackManifest.model_validate(_load(pack_dir / "pack.yaml"))
        files = manifest.files
        raw = {k: _load(pack_dir / files[k]) for k in (
            "concepts", "prerequisites", "competencies", "misconceptions", "interventions",
            "activities", "assessments", "mastery_policy")}
        assessments = {}
        for a in _with_defaults(raw["assessments"], "assessments"):
            a["items"] = [{**it, "role": "assessment", "assessment_id": a["id"]} for it in a["items"]]
            assessments[a["id"]] = Assessment.model_validate(a)
        summary_raw = (_load(pack_dir / files["summary"]) if "summary" in files else None) or {}
        sections = [{**x, "kind": "essential"} for x in _with_defaults(summary_raw, "essentials")]
        sections += [{**x, "kind": "method"} for x in _with_defaults(summary_raw, "methods")]
        hints_raw = (_load(pack_dir / files["hints"]) if "hints" in files else None) or {}
        course_path = pack_dir / files.get("course", "course.md")
        pack = Pack(
            manifest=manifest,
            concepts={c["id"]: Concept.model_validate(c) for c in _with_defaults(raw["concepts"], "concepts")},
            concept_relations=[ConceptRelation.model_validate(r) for r in raw["concepts"].get("relations", [])],
            prerequisites={p["id"]: Prerequisite.model_validate(p)
                           for p in _with_defaults(raw["prerequisites"], "prerequisites")},
            competencies={c["id"]: Competency.model_validate(c)
                          for c in _with_defaults(raw["competencies"], "competencies")},
            misconceptions={m["id"]: Misconception.model_validate(m)
                            for m in _with_defaults(raw["misconceptions"], "misconceptions")},
            interventions={i["id"]: Intervention.model_validate(i)
                           for i in _with_defaults(raw["interventions"], "interventions")},
            activities={a["id"]: Activity.model_validate(a)
                        for a in _with_defaults(raw["activities"], "activities")},
            assessments=assessments,
            policy=MasteryPolicy.model_validate(raw["mastery_policy"]),
            methods={x["id"]: Method.model_validate(x) for x in sections},
            hints={x["id"]: HintLadder.model_validate(x) for x in _with_defaults(hints_raw, "ladders")},
            course_markdown=course_path.read_text(encoding="utf-8") if course_path.exists() else None,
        )
    except (ValidationError, KeyError, FileNotFoundError) as exc:
        raise PackInvalid([f"lecture du pack : {exc}"]) from exc
    return pack


@dataclass
class PackReport:
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def validate_pack(pack: Pack) -> PackReport:
    """Cohérence des références + vérification mathématique par le moteur de domaine."""
    r = PackReport()
    fail = r.errors.append
    comps, miscs, intvs = pack.competencies, pack.misconceptions, pack.interventions
    acts, items = pack.activities, pack.items

    all_ids = [*pack.concepts, *pack.prerequisites, *comps, *miscs, *intvs, *acts, *items, *pack.methods,
               *pack.hints]
    dup = sorted({i for i in all_ids if all_ids.count(i) > 1})
    if dup:
        fail(f"identifiants dupliqués : {dup}")
    for rel in pack.concept_relations:
        for k in (rel.from_, rel.to):
            if k not in pack.concepts:
                fail(f"relation de notion vers {k} inconnu")
    for c in comps.values():
        for k in c.concepts:
            if k not in pack.concepts:
                fail(f"{c.id} : notion {k} inconnue")
        for p in c.prerequisites:
            if p not in pack.prerequisites:
                fail(f"{c.id} : prérequis {p} inconnu")
        for q in c.requires:
            if q not in comps:
                fail(f"{c.id} : compétence requise {q} inconnue")
    for m in miscs.values():
        for c in m.competencies:
            if c not in comps:
                fail(f"{m.id} : compétence {c} inconnue")
        for i in m.interventions:
            if i not in intvs:
                fail(f"{m.id} : intervention {i} inconnue")
    for i in intvs.values():
        for m in i.targets:
            if m not in miscs:
                fail(f"{i.id} : erreur type {m} inconnue")
        for a in i.activities + i.verification:
            if a not in acts:
                fail(f"{i.id} : activité {a} inconnue")
    for a in list(acts.values()) + list(items.values()):
        for c in a.competencies:
            if c.id not in comps:
                fail(f"{a.id} : compétence {c.id} inconnue")
        for m in a.discriminates:
            if m not in miscs:
                fail(f"{a.id} : erreur type {m} inconnue")
        if a.prerequisite is not None:
            if a.prerequisite not in pack.prerequisites:
                fail(f"{a.id} : prérequis {a.prerequisite} inconnu")
            if a.competencies or a.discriminates:
                fail(f"{a.id} : un exercice de rappel de prérequis ne vise ni compétence ni erreur type du chapitre")
    for mt in pack.methods.values():
        for c in mt.competencies:
            if c not in comps:
                fail(f"{mt.id} : compétence {c} inconnue")
        for tip in mt.tips:
            for x in tip.misconceptions:
                if x not in miscs:
                    fail(f"{mt.id} : erreur type {x} inconnue (astuce)")
        for k, ex in enumerate(mt.examples):
            if not ex.worked_solution:
                fail(f"{mt.example_code(k)} : un exemple résolu doit avoir un corrigé ligne à ligne")
            ctx = ex.expected.get("context_answer")
            if ctx is not None and str(ctx) not in (ex.conclusion or ""):
                fail(f"{mt.example_code(k)} : la conclusion doit annoncer la réponse vérifiée ({ctx})")
            if len(ex.comments) > len(ex.worked_solution):
                fail(f"{mt.example_code(k)} : plus de commentaires que de lignes de corrigé")
    targets: dict[str, str] = {}
    for h in pack.hints.values():
        if (h.misconception is None) == (h.competency is None):
            fail(f"{h.id} : une échelle d'indices vise soit une erreur type, soit une compétence")
        if h.misconception and h.misconception not in miscs:
            fail(f"{h.id} : erreur type {h.misconception} inconnue")
        if h.competency and h.competency not in comps:
            fail(f"{h.id} : compétence {h.competency} inconnue")
        target = h.misconception or h.competency or ""
        if target in targets:
            fail(f"{h.id} : {target} a déjà une échelle d'indices ({targets[target]})")
        targets[target] = h.id
        if h.method and h.method not in pack.methods:
            fail(f"{h.id} : fiche méthode {h.method} inconnue")
        ex = h.example
        if ex is not None:
            if not ex.worked_solution and ex.figure is None:
                fail(f"{h.example_code()} : un exemple résolu doit avoir un corrigé ligne à ligne ou une figure")
            ctx = ex.expected.get("context_answer")
            if ctx is not None and str(ctx) not in (ex.conclusion or ""):
                fail(f"{h.example_code()} : la conclusion doit annoncer la réponse vérifiée ({ctx})")
            if len(ex.comments) > len(ex.worked_solution):
                fail(f"{h.example_code()} : plus de commentaires que de lignes de corrigé")
    _check_acyclic(pack, fail)

    engine = engine_for(pack)
    for a in list(acts.values()) + list(items.values()):
        r.errors.extend(engine.check_activity(a))
    for mt in pack.methods.values():
        for k, ex in enumerate(mt.examples):
            r.errors.extend(engine.check_activity(ex.as_activity(mt.example_code(k), mt.competencies)))
    for h in pack.hints.values():
        if h.example is None:
            continue
        ex_act = h.example.as_activity(h.example_code(), [h.competency] if h.competency else
                                       list(miscs[h.misconception].competencies) if h.misconception in miscs else [])
        r.errors.extend(engine.check_activity(ex_act))
        # L'exemple semblable ne doit jamais être l'énoncé d'un exercice du pack : il en donnerait la réponse.
        for a in list(acts.values()) + list(items.values()):
            if engine.same_problem(ex_act, a):
                fail(f"{h.example_code()} : l'exemple reprend l'énoncé de {a.id}")
    for m in miscs.values():
        r.errors.extend(engine.check_misconception(m))
    return r


def _check_acyclic(pack: Pack, fail) -> None:
    state: dict[str, int] = {}

    def visit(c: str) -> None:
        if state.get(c) == 1:
            fail(f"cycle dans le graphe des compétences autour de {c}")
            return
        if state.get(c) == 2:
            return
        state[c] = 1
        for q in pack.competencies[c].requires:
            if q in pack.competencies:
                visit(q)
        state[c] = 2

    for c in pack.competencies:
        visit(c)


def read_and_validate(pack_dir: Path | str) -> Pack:
    pack = read_pack_dir(pack_dir)
    report = validate_pack(pack)
    if not report.ok:
        raise PackInvalid(report.errors)
    return pack
