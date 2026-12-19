"""Capsules interactives dans l'application (docs/10-capsules-interactives.md).

  - Livrées avec le pack (`import_pack_capsules`, au chargement du pack) : une brique de `data/capsules/` dont le
    champ `cible` nomme le pack et une de ses erreurs types est importée au statut « proposée ». Un rechargement
    ne touche jamais une capsule déjà décidée par l'enseignant.
  - Préparées à froid par le LLM (`prepare_capsules`, commande `prepare-capsules`, la nuit) : une brique par
    besoin qui n'en a pas encore, à partir des passages du cours validé (RAG). Le code la vérifie
    (app/core/capsules.py) ; une brique qui échoue est rejetée d'office et n'est jamais montrée.
  - Relue par l'enseignant dans « À valider » (`decide`) : aperçu dans le lecteur, puis valider ou rejeter.
  - Proposée à l'élève par le recommandeur, seulement dans les cas opportuns (`offers`, core/recommender.py).
  - Résultat de l'élève (`record_result`) : gardé tel quel, et relu par le recommandeur.

Besoins qui peuvent recevoir une capsule : les erreurs types DU CHAPITRE qui ont une intervention prévue ; la
capsule est proposée quand l'erreur a résisté à la remédiation. Jamais un exercice : tous les exercices n'ont pas
de capsule. Les prérequis des classes antérieures n'ont pas de capsule : ils ont leurs exercices de rappel.
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.ai.embeddings import Embedder
from app.ai.retrieval import Retriever
from app.core.capsules import summarize_result, verify
from app.core.recommender import CapsuleOffer
from app.i18n.detect import detect_language
from app.i18n.messages import tr, ui_language
from app.llm.prompts import CapsuleDraft
from app.llm.provider import LlmOutputInvalid, LlmService, LlmUnavailable
from app.packs.schema import Pack
from app.services.rephrasing import passages_block

PROMPT_ID = "generate_capsule"
SUBJECTS = {"mathematiques": ("Mathématiques", "#0B7F6B"), "francais": ("Français", "#B5381F"),
            "histoire": ("Histoire", "#8A5A12"), "svt": ("SVT", "#2F7A3A"), "anglais": ("Anglais", "#2D4FA8")}
SEUILS = {"valide": 0.8, "consolidation": 0.5, "erreurs_activites": 4}
REVISION = {"valide": 7, "consolidation": 2, "remediation": 1}


def capsules_dir(pack_dir: Path) -> Path:
    """data/packs/<pack>/ → data/capsules/."""
    return Path(pack_dir).resolve().parent.parent / "capsules"


# --------------------------------------------------------------------------- livrées avec le pack
def _target_of(pack: Pack, kind: str, code: str) -> tuple[str, str]:
    if kind == "prerequisite":
        p = pack.prerequisites[code]
        return p.label, p.level or ""
    mis = pack.misconceptions[code]
    return mis.label, (pack.manifest.level or {}).get("target", "")


def import_pack_capsules(db: Session, pack: Pack, pack_row: m.ChapterPack, folder: Path) -> list[str]:
    """Capsules livrées pour ce chapitre : les briques de `folder` dont le champ `cible` nomme ce pack et une
    erreur type du chapitre (`{"pack": …, "type": "misconception", "code": "M02"}`). Renvoie les codes ajoutés."""
    added = []
    for path in sorted(Path(folder).glob("*.json")) if Path(folder).is_dir() else []:
        try:
            brique = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        cible = brique.get("cible") if isinstance(brique, dict) else None
        if not isinstance(cible, dict) or cible.get("pack") != pack.manifest.id:
            continue
        kind, target = cible.get("type"), cible.get("code")
        if kind != "misconception" or target not in pack.misconceptions:
            continue  # une capsule porte sur le chapitre ; les prérequis ont leurs exercices de rappel
        code = path.stem
        if db.scalar(select(m.Capsule.id).where(m.Capsule.pack_id == pack_row.id, m.Capsule.code == code)):
            continue
        problems = verify(brique)
        db.add(m.Capsule(pack_id=pack_row.id, code=code, target_kind=kind, target_code=target,
                         title=brique.get("titre") or pack.misconceptions[target].label, brique=brique,
                         origin="pack", status="rejected" if problems else "proposed",
                         guard="; ".join(problems) or None))
        added.append(code)
    db.flush()
    return added


# --------------------------------------------------------------------------- préparées par le LLM
def candidate_targets(pack: Pack) -> list[tuple[str, str]]:
    """Besoins qui peuvent recevoir une capsule : les erreurs types du chapitre qui ont une intervention (une
    capsule sert quand la remédiation n'a pas suffi). Les prérequis n'en reçoivent pas : exercices de rappel."""
    return [("misconception", c) for c in sorted(pack.misconceptions) if pack.misconceptions[c].interventions]


def _slug(text: str) -> str:
    import unicodedata

    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:60]


def to_brique(d: CapsuleDraft, pack: Pack, kind: str, code: str) -> dict[str, Any]:
    """Brique du lecteur à partir de la sortie du LLM. Les champs fixes (seuils, révisions…) viennent du code."""
    subject, color = SUBJECTS.get(pack.manifest.discipline, (pack.manifest.discipline.capitalize(), "#0B7F6B"))
    label, level = _target_of(pack, kind, code)
    acts = []
    for a in d.activites:
        base = {"type": a.geste, "consigne": a.consigne, "err": a.err}
        if a.geste == "trier":
            ids = {c: f"c{i + 1}" for i, c in enumerate(a.cases)}
            acts.append(base | {"categories": [{"id": v, "nom": k} for k, v in ids.items()],
                                "elements": [{"t": e.t, "cat": ids.get(e.case, "?"), "err": e.err,
                                              "pourquoi": e.pourquoi} for e in a.etiquettes]})
        elif a.geste == "ordonner":
            acts.append(base | {"elements": a.dans_l_ordre})
        elif a.geste == "completer":
            acts.append(base | {"items": [p.model_dump() for p in a.phrases]})
        else:
            acts.append(base | {"paires": a.paires})
    # Titres fixes du lecteur dans la langue de la capsule (celle du cours, reprise par l'IA).
    with ui_language(detect_language(f"{d.titre} {d.objectif} {' '.join(d.retenir)}")):
        who_right, board = tr("capsule.whoRight"), tr("capsule.board")
    return {
        "id_besoin": f"{pack.manifest.id}:{code}", "cible": {"pack": pack.manifest.id, "type": kind, "code": code},
        "statut": "propose", "niveau": level, "matiere": subject,
        "couleur": color, "chapitre": pack.manifest.title, "besoin": label, "titre": d.titre,
        "diagnostic": d.diagnostic, "objectif": d.objectif, "duree_min": 8,
        "erreurs": {e.code: e.libelle for e in d.erreurs},
        "situation": {"titre": who_right, **d.situation.model_dump()},
        "methode": {"titre": d.methode_titre, "regles": [r.model_dump() for r in d.regles]},
        "demonstration": {"titre": board, "sujet": d.demonstration_sujet,
                          "etapes": [e.model_dump(exclude_none=True) for e in d.etapes]},
        "activites": acts, "quiz": [q.model_dump() for q in d.quiz], "retenir": d.retenir,
        "question_reformulation": d.question_reformulation, "seuils": SEUILS, "revision_jours": REVISION}


def _sources(pack: Pack, retriever: Retriever | None, kind: str, code: str) -> list[dict[str, Any]]:
    if retriever is None:
        return []
    if kind == "misconception":
        found = retriever.for_object("misconception", code, k=3)
    else:
        p = pack.prerequisites[code]
        found = retriever.search(f"{p.label}. {p.description}", k=3)
    return [x.as_dict() for x in found]


@dataclass
class PrepareReport:
    proposed: int = 0
    rejected: int = 0
    skipped: int = 0
    failed: int = 0

    def summary(self) -> str:
        return (f"{self.proposed} capsule(s) à valider, {self.rejected} écartée(s) par la vérification, "
                f"{self.skipped} besoin(s) qui en ont déjà une, {self.failed} échec(s) du modèle.")


def prepare_capsules(db: Session, pack: Pack, pack_row: m.ChapterPack, svc: LlmService, embedder: Embedder | None,
                     *, limit: int | None = None, only: str | None = None, on_progress=None) -> PrepareReport:
    """Une capsule par besoin qui n'en a pas encore (ni proposée, ni validée)."""
    report = PrepareReport()
    retriever = Retriever(db, pack, pack_row, None, embedder)
    subject = SUBJECTS.get(pack.manifest.discipline, (pack.manifest.discipline, ""))[0]
    for kind, code in candidate_targets(pack):
        if only and code != only:
            continue
        if limit is not None and report.proposed + report.rejected >= limit:
            break
        exists = db.scalar(select(m.Capsule.id).where(
            m.Capsule.pack_id == pack_row.id, m.Capsule.target_kind == kind, m.Capsule.target_code == code,
            m.Capsule.status.in_(("proposed", "validated"))).limit(1))
        if exists:
            report.skipped += 1
            continue
        label, level = _target_of(pack, kind, code)
        if kind == "prerequisite":
            p = pack.prerequisites[code]
            desc, examples = p.description, "; ".join(p.indicators)
            errors = [f"{x.id} {x.label}" for x in pack.misconceptions.values() if code in x.related_prerequisites]
        else:
            x = pack.misconceptions[code]
            desc = f"{x.description} Cause probable : {x.likely_cause}".strip()
            examples = "; ".join(f"{k} : {v}" for k, v in x.example.items())
            errors = [f"{x.id} {x.label}"]
        sources = _sources(pack, retriever, kind, code)
        block, ids = passages_block(sources)
        try:
            out, call = svc.run(PROMPT_ID, {
                "target_kind": "prérequis d'une classe antérieure" if kind == "prerequisite" else "erreur type",
                "target_label": label, "target_description": desc or "—", "target_examples": examples or "—",
                "related_errors": "; ".join(errors) or "—", "subject": subject, "level": level or "collège",
                "passages": block})
        except (LlmUnavailable, LlmOutputInvalid):
            report.failed += 1
            db.commit()
            continue
        brique = to_brique(out, pack, kind, code)
        problems = verify(brique)
        if any(c not in ids for c in out.cited):
            problems.append("cite un passage qui ne lui a pas été fourni")
        row = m.Capsule(pack_id=pack_row.id, code=f"{code.lower()}-{_slug(out.titre) or 'capsule'}",
                        target_kind=kind, target_code=code, title=out.titre, brique=brique, origin="ai",
                        status="rejected" if problems else "proposed", guard="; ".join(problems) or None,
                        sources=[s | {"id": sid, "cited": sid in out.cited} for sid, s in zip(ids, sources,
                                                                                                strict=True)],
                        llm_call_id=call.id if call else None)
        # deux essais pour le même besoin ne doivent pas se heurter à l'unicité du code
        while db.scalar(select(m.Capsule.id).where(m.Capsule.pack_id == pack_row.id, m.Capsule.code == row.code)):
            row.code = f"{row.code[:110]}-{datetime.now(UTC):%H%M%S%f}"
        db.add(row)
        db.flush()
        report.rejected += bool(problems)
        report.proposed += not problems
        db.commit()  # le lot est long sur CPU : chaque capsule est gardée
        if on_progress:
            on_progress(kind, code, row, report)
    return report


# --------------------------------------------------------------------------- relecture par l'enseignant
def decide(db: Session, row: m.Capsule, user: m.User, decision: str) -> None:
    """Valider ou rejeter une capsule proposée. Journalisé (RG-T09)."""
    if row.status != "proposed":
        raise ValueError("Cette capsule a déjà été traitée")
    if decision == "validate" and (problems := verify(row.brique)):
        raise ValueError("La capsule ne passe pas la vérification : " + "; ".join(problems))
    row.status = {"validate": "validated", "reject": "rejected"}[decision]
    row.decided_by, row.decided_at = user.id, datetime.now(UTC)
    db.add(m.AuditLog(actor=f"user:{user.username}", action=f"capsule.{decision}", object_type="capsule",
                      object_id=row.id, details={"code": row.code, "target": row.target_code}))


# --------------------------------------------------------------------------- élève
def offers(db: Session, pack_row: m.ChapterPack, student_id, course_id) -> tuple[list[CapsuleOffer], bool]:
    """Capsules validées du chapitre, avec ce que l'élève en a fait ; et s'il en a déjà fait une aujourd'hui."""
    rows = db.scalars(select(m.Capsule).where(m.Capsule.pack_id == pack_row.id, m.Capsule.status == "validated")
                      .order_by(m.Capsule.decided_at)).all()
    if not rows:
        return [], False
    results = db.scalars(select(m.CapsuleResult).where(m.CapsuleResult.student_id == student_id,
                                                       m.CapsuleResult.course_id == course_id)
                         .order_by(m.CapsuleResult.created_at)).all()
    out = []
    for c in rows:
        mine = [r for r in results if r.capsule_id == c.id]
        out.append(CapsuleOffer(str(c.id), c.title, c.target_kind, c.target_code, [r.decision for r in mine],
                                mine[-1].next_review.date() if mine and mine[-1].next_review else None))
    today = date.today()
    return out, any(r.created_at.astimezone().date() == today for r in results)


def after_test_offer(db: Session, student: m.User, record_id: str) -> dict[str, Any] | None:
    """Après un contrôle (docs/27), la capsule qui reprend l'erreur type EN COURS de l'élève sur une compétence du
    parcours de lacunes, si le professeur l'a validée. C'est le cas opportun : la note confirme que l'erreur
    résiste. Mêmes garde-fous qu'après le cours : une capsule par jour, une capsule réussie ne revient pas, une
    capsule « à reprendre » revient une fois à sa date. Lecture seule : rien n'est marqué, la note non plus."""
    from app.api.common import course_pack_row, load_pack_cached
    from app.services import moodle
    from app.services import remediation as rem

    plan = moodle.plan(db, student, record_id, touch=False)
    crs = db.scalar(select(m.Course).where(m.Course.code == plan["course"]["code"]))
    pack_row = course_pack_row(db, crs)
    pack = load_pack_cached(db, pack_row)
    comps = {link.id for part in plan["parts"] for step in part["steps"]
             if (a := pack.activities.get(step["activity"])) is not None for link in a.competencies}
    known = rem.student_misconceptions(db, student, crs)
    caps, today_done = offers(db, pack_row, student.id, crs.id)
    if today_done or plan.get("done") or not plan.get("below"):
        return None
    for c in caps:
        mc = pack.misconceptions.get(c.target) if c.target_kind == "misconception" else None
        if mc is None or known.get(mc.id) != "active" or not comps & set(mc.competencies):
            continue
        if c.due(date.today()):
            return {"id": c.id, "title": c.title, "course": crs.code, "again": bool(c.decisions)}
    return None


def my_capsules(db: Session, student: m.User, course: m.Course) -> list[dict[str, Any]]:
    """Capsules que l'élève a déjà rencontrées dans ce cours, pour les revoir depuis son dossier « Cours ».
    Une capsule jamais proposée n'y figure pas : on ne la découvre que dans les cas opportuns."""
    rows = db.execute(select(m.Capsule, m.CapsuleResult)
                      .join(m.CapsuleResult, m.CapsuleResult.capsule_id == m.Capsule.id)
                      .where(m.CapsuleResult.student_id == student.id, m.CapsuleResult.course_id == course.id,
                             m.Capsule.status == "validated")
                      .order_by(m.CapsuleResult.created_at)).all()
    out: dict[uuid.UUID, dict[str, Any]] = {}
    for cap, res in rows:
        e = out.setdefault(cap.id, {"id": str(cap.id), "title": cap.title, "passages": 0})
        e["passages"] += 1
        e["decision"] = res.decision
        e["at"] = res.created_at
        e["next_review"] = res.next_review
    return sorted(out.values(), key=lambda x: x["at"], reverse=True)


def record_result(db: Session, capsule: m.Capsule, student: m.User, course: m.Course,
                  payload: dict[str, Any], row_id: uuid.UUID | None = None) -> m.CapsuleResult:
    s = summarize_result(payload)
    if s["decision"] is None or s["total"] <= 0:
        raise ValueError("Résultat incomplet : la capsule n'est pas terminée")
    decision = "remediation" if s["demande_aide"] else s["decision"]
    days = (capsule.brique.get("revision_jours") or REVISION).get(decision)
    # même horloge que les traces : une trace peut être datée un peu en avant (deux essais dans la même minute)
    last = db.scalar(select(m.LearningEvent.occurred_at).where(m.LearningEvent.student_id == student.id)
                     .order_by(m.LearningEvent.occurred_at.desc()).limit(1))
    now = datetime.now(UTC)
    row = m.CapsuleResult(id=row_id or uuid.uuid4(), created_at=max(now, last + timedelta(seconds=1)) if last else now,
                          capsule_id=capsule.id, student_id=student.id, course_id=course.id, decision=decision,
                          score=s["score"], total=s["total"], help_requested=s["demande_aide"],
                          next_review=datetime.now(UTC) + timedelta(days=days) if days is not None else None,
                          payload=payload)
    db.add(row)
    db.flush()
    from app.services import xapi  # import tardif : xapi ne dépend pas des capsules

    xapi.record_capsule(db, row)
    return row


def prerequisite_results(db: Session, pack_row: m.ChapterPack, student_id, course_id) -> \
        list[tuple[datetime, str, bool]]:
    """Capsules de prérequis terminées, comme preuves pour le recommandeur : (date, prérequis, réussie ?).
    « Acquis » compte comme une réussite, « à reprendre » comme un échec ; « presque acquis » ne tranche pas."""
    rows = db.execute(select(m.CapsuleResult.created_at, m.Capsule.target_code, m.CapsuleResult.decision)
                      .join(m.Capsule, m.Capsule.id == m.CapsuleResult.capsule_id)
                      .where(m.Capsule.pack_id == pack_row.id, m.Capsule.target_kind == "prerequisite",
                             m.CapsuleResult.student_id == student_id, m.CapsuleResult.course_id == course_id))
    return [(t, p, d == "valide") for t, p, d in rows if d != "consolidation"]
