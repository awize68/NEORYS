"""Chargeur de pack : fichiers YAML -> tables du référentiel (docs/02 §5).

Règles :
  - le pack est rejeté en bloc si la validation (références + mathématiques) échoue ;
  - le `code` est la clé de rapprochement ;
  - un objet dont le contenu change reçoit une nouvelle version ; chaque version est conservée
    dans `content_revision` ;
  - un objet absent du nouveau pack passe à `to_review` (jamais supprimé) ;
  - les tables de liaison d'un objet présent dans le pack sont reconstruites.

`pack_from_db` fait le chemin inverse : il reconstruit le `Pack` du domaine depuis la base,
pour que le cœur travaille toujours sur le référentiel tel qu'il est enregistré (et validé).
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import models as m
from app.packs import schema as s
from app.packs.yaml_source import read_and_validate

EXTRACTION_ORIGIN = "resource_extraction"
"""Marque, dans provenance_detail, les objets nés de la validation d'un élément extrait d'une ressource."""

PROVENANCE_MAP = {"teacher_authored": "teacher", "ai_extraction": "ai"}


@dataclass
class LoadReport:
    pack_code: str
    pack_version: str
    created: dict[str, int] = field(default_factory=dict)
    updated: dict[str, int] = field(default_factory=dict)
    to_review: dict[str, int] = field(default_factory=dict)

    def bump(self, kind: str, table: str) -> None:
        d = getattr(self, kind)
        d[table] = d.get(table, 0) + 1

    def summary(self) -> str:
        def fmt(d):
            return ", ".join(f"{k} {v}" for k, v in sorted(d.items())) or "aucun"
        return (f"Pack {self.pack_code} v{self.pack_version} : créés [{fmt(self.created)}] ; "
                f"nouvelles versions [{fmt(self.updated)}] ; à réviser [{fmt(self.to_review)}]")


def _provenance(obj: s._Base, default_ref: str | None = None) -> tuple[str, str | None]:
    p = getattr(obj, "provenance", None) or {}
    if isinstance(p, dict):
        ptype = PROVENANCE_MAP.get(p.get("type", "teacher_authored"), p.get("type", "teacher"))
        return ptype, p.get("source_ref") or default_ref
    return "teacher", default_ref


def _checksum(pack_dir: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(pack_dir.glob("*")):
        if f.is_file():
            h.update(f.name.encode())
            h.update(f.read_bytes())
    return h.hexdigest()


class _Upserter:
    def __init__(self, db: Session, pack_row: m.ChapterPack, report: LoadReport):
        self.db, self.pack, self.report = db, pack_row, report
        self.seen: dict[type, set[str]] = {}
        self.ids: dict[tuple[type, str], uuid.UUID] = {}

    def upsert(self, model: type, code: str, snapshot: dict[str, Any], **fields: Any):
        self.seen.setdefault(model, set()).add(code)
        row = self.db.scalar(select(model).where(model.pack_id == self.pack.id, model.code == code))
        table = model.__tablename__
        snap = json.loads(json.dumps(snapshot, default=str, sort_keys=True))
        if row is None:
            row = model(pack_id=self.pack.id, code=code, version=1, **fields)
            self.db.add(row)
            self.db.flush()
            self.report.bump("created", table)
            self._revision(table, row, snap)
        else:
            last = self.db.scalar(select(m.ContentRevision).where(
                m.ContentRevision.object_type == table, m.ContentRevision.object_id == row.id,
            ).order_by(m.ContentRevision.version.desc()).limit(1))
            if last is None or last.snapshot != snap or row.validation_status == "to_review":
                for k, v in fields.items():
                    setattr(row, k, v)
                if last is None or last.snapshot != snap:
                    row.version += 1
                    self._revision(table, row, snap)
                    self.report.bump("updated", table)
        self.ids[(model, code)] = row.id
        return row

    def _revision(self, table: str, row, snap) -> None:
        self.db.add(m.ContentRevision(object_type=table, object_id=row.id, version=row.version, snapshot=snap))

    def id(self, model: type, code: str) -> uuid.UUID:
        return self.ids[(model, code)]

    def mark_missing(self) -> None:
        for model, codes in self.seen.items():
            for row in self.db.scalars(select(model).where(model.pack_id == self.pack.id, model.code.not_in(codes))):
                if (row.provenance_detail or {}).get("origin") == EXTRACTION_ORIGIN:
                    continue  # objet créé par validation d'une extraction : il n'a jamais été dans les YAML
                if row.validation_status != "to_review":
                    row.validation_status = "to_review"
                    self.report.bump("to_review", model.__tablename__)


def load_pack(db: Session, pack_dir: Path | str) -> LoadReport:
    """Valide puis charge (ou met à jour) un pack. Ne fait pas de commit."""
    pack_dir = Path(pack_dir)
    pack = read_and_validate(pack_dir)
    man = pack.manifest
    report = LoadReport(man.id, man.version)

    row = db.scalar(select(m.ChapterPack).where(m.ChapterPack.code == man.id))
    if row is None:
        row = m.ChapterPack(code=man.id)
        db.add(row)
    row.version = man.version
    row.title = man.title
    row.discipline = man.discipline
    row.level = man.level
    row.locale = man.locale
    row.domain_engine = man.domain_engine.id
    row.domain_engine_config = man.domain_engine.model_dump()
    row.validation_status = man.validation_status
    row.source_checksum = _checksum(pack_dir)
    row.loaded_at = datetime.now(UTC)
    db.flush()

    up = _Upserter(db, row, report)
    _load_content(db, up, pack)
    up.mark_missing()
    _load_policy(db, row, pack.policy)
    _load_course_resource(db, row, pack)
    db.flush()
    from app.services.capsules import capsules_dir, import_pack_capsules

    for code in import_pack_capsules(db, pack, row, capsules_dir(pack_dir)):
        report.bump("created", f"capsule {code}")
    db.add(m.AuditLog(actor="system:pack_loader", action="pack.load", object_type="chapter_pack",
                      object_id=row.id, details={"summary": report.summary()}))
    return report


def _common(obj, default_ref: str | None = None) -> dict[str, Any]:
    ptype, ref = _provenance(obj, default_ref)
    status = getattr(obj, "validation_status", None) or "proposed"
    return {"provenance_type": ptype, "provenance_ref": ref, "validation_status": status}


def _clear_links(db: Session, link_model, column, ids: list[uuid.UUID]) -> None:
    if ids:
        db.execute(delete(link_model).where(column.in_(ids)))


def _load_content(db: Session, up: _Upserter, pack: s.Pack) -> None:
    # --- notions
    for c in pack.concepts.values():
        common = _common(c, c.source_ref)
        if c.source_ref:
            common["provenance_type"] = "document"
        up.upsert(m.Concept, c.id, c.model_dump(), label=c.label, definition=c.definition, **common)
    # --- prérequis
    for p in pack.prerequisites.values():
        up.upsert(m.Prerequisite, p.id, p.model_dump(), label=p.label, description=p.description,
                  level=p.level, capsule=p.capsule, **_common(p))
    # --- compétences
    for c in pack.competencies.values():
        up.upsert(m.Competency, c.id, c.model_dump(), label=c.label, description=c.description,
                  student_label=c.student_label, **_common(c, "pack:competencies.yaml"))
    # --- interventions, erreurs types, activités (les liaisons viennent après)
    for i in pack.interventions.values():
        up.upsert(m.Intervention, i.id, i.model_dump(), label=i.label, kind=i.kind, explanation=i.explanation.strip(),
                  priority=i.priority, duration_min=i.duration_min, success_rule=i.success_rule, **_common(i))
    for mi in pack.misconceptions.values():
        up.upsert(m.Misconception, mi.id, mi.model_dump(), label=mi.label, description=mi.description,
                  likely_cause=mi.likely_cause, example_from=mi.example.get("from"),
                  example_to=mi.example.get("to"), **_common(mi))
    all_acts = list(pack.activities.values()) + list(pack.items.values())
    now = datetime.now(UTC)
    for a in all_acts:
        exp, nl = a.expected, a.expected.get("number_line") or {}
        up.upsert(
            m.Activity, a.id, a.model_dump(),
            title=a.title, type=a.type, statement=a.statement,
            math_relation=a.math.get("relation"), math_candidate=a.math.get("candidate"),
            math_claim=a.math.get("claim"), expected_solution=exp.get("solution"),
            expected_number_line_bound=None if not nl else str(nl.get("bound")),
            expected_number_line_closed=nl.get("closed"), expected_number_line_side=nl.get("side"),
            expected_boolean=exp.get("boolean"), expected_justification=exp.get("justification"),
            context_answer=exp.get("context_answer"), context_rule=exp.get("context_rule"),
            role=a.role, difficulty=a.difficulty, input_mode=a.input_mode, engine_checked_at=now,
            prerequisite_id=up.id(m.Prerequisite, a.prerequisite) if a.prerequisite else None,
            **_common(a),
        )
    for k, mt in enumerate(pack.methods.values()):
        dump = mt.model_dump(exclude_none=True)
        up.upsert(m.Method, mt.id, dump, kind=mt.kind, label=mt.label, summary=mt.summary.strip(), order=k,
                  steps=mt.steps, tips=dump.get("tips", []), examples=dump.get("examples", []),
                  **_common(mt, mt.source_ref))
    for h in pack.hints.values():
        dump = h.model_dump(exclude_none=True)
        up.upsert(m.HintLadder, h.id, dump, nudge=h.nudge.strip(), nudge_error=h.nudge_error,
                  rule=h.rule.strip(), method_code=h.method, example=dump.get("example"),
                  misconception_id=up.id(m.Misconception, h.misconception) if h.misconception else None,
                  competency_id=up.id(m.Competency, h.competency) if h.competency else None,
                  **_common(h, "pack:hints.yaml"))
    for asm in pack.assessments.values():
        dump = asm.model_dump(exclude={"items"}) | {"items": [it.id for it in asm.items]}
        up.upsert(m.Assessment, asm.id, dump, title=asm.title, duration_min=asm.duration_min,
                  total_points=asm.total_points, **_common(asm))
    db.flush()

    # --- liaisons (reconstruites pour les objets présents dans le pack)
    cid = lambda code: up.id(m.Concept, code)  # noqa: E731
    comp = lambda code: up.id(m.Competency, code)  # noqa: E731
    pre = lambda code: up.id(m.Prerequisite, code)  # noqa: E731
    mis = lambda code: up.id(m.Misconception, code)  # noqa: E731
    itv = lambda code: up.id(m.Intervention, code)  # noqa: E731
    act = lambda code: up.id(m.Activity, code)  # noqa: E731

    concept_ids = [cid(c) for c in pack.concepts]
    _clear_links(db, m.ConceptRelation, m.ConceptRelation.from_id, concept_ids)
    for r in pack.concept_relations:
        db.add(m.ConceptRelation(from_id=cid(r.from_), to_id=cid(r.to), type=r.type))

    pre_ids = [pre(p) for p in pack.prerequisites]
    _clear_links(db, m.PrerequisiteIndicator, m.PrerequisiteIndicator.prerequisite_id, pre_ids)
    for p in pack.prerequisites.values():
        for k, text in enumerate(p.indicators):
            db.add(m.PrerequisiteIndicator(prerequisite_id=pre(p.id), order=k, text=text))

    comp_ids = [comp(c) for c in pack.competencies]
    for link in (m.CompetencyCriterion, m.CompetencyConcept, m.CompetencyRequirement, m.CompetencyPrerequisite):
        _clear_links(db, link, link.competency_id, comp_ids)
    for c in pack.competencies.values():
        for k, text in enumerate(c.observable_criteria):
            db.add(m.CompetencyCriterion(competency_id=comp(c.id), order=k, text=text))
        for k in c.concepts:
            db.add(m.CompetencyConcept(competency_id=comp(c.id), concept_id=cid(k)))
        for q in c.requires:
            db.add(m.CompetencyRequirement(competency_id=comp(c.id), required_id=comp(q)))
        for p in c.prerequisites:
            db.add(m.CompetencyPrerequisite(competency_id=comp(c.id), prerequisite_id=pre(p)))

    mis_ids = [mis(x) for x in pack.misconceptions]
    for link in (m.MisconceptionCompetency, m.MisconceptionDetector, m.MisconceptionIntervention,
                 m.MisconceptionPrerequisite):
        _clear_links(db, link, link.misconception_id, mis_ids)
    for mi in pack.misconceptions.values():
        for c in mi.competencies:
            db.add(m.MisconceptionCompetency(misconception_id=mis(mi.id), competency_id=comp(c)))
        for k, d in enumerate(mi.detectors):
            extra = d.model_dump(exclude={"type", "mutation", "rule"})
            db.add(m.MisconceptionDetector(misconception_id=mis(mi.id), order=k, type=d.type,
                                           rule=d.mutation or d.rule or "", params=extra or None))
        for k, i in enumerate(mi.interventions):
            db.add(m.MisconceptionIntervention(misconception_id=mis(mi.id), intervention_id=itv(i), order=k))
        for p in mi.related_prerequisites:
            db.add(m.MisconceptionPrerequisite(misconception_id=mis(mi.id), prerequisite_id=pre(p)))

    itv_ids = [itv(i) for i in pack.interventions]
    _clear_links(db, m.InterventionTarget, m.InterventionTarget.intervention_id, itv_ids)
    _clear_links(db, m.InterventionActivity, m.InterventionActivity.intervention_id, itv_ids)
    for i in pack.interventions.values():
        for t in i.targets:
            db.add(m.InterventionTarget(intervention_id=itv(i.id), misconception_id=mis(t)))
        for k, a in enumerate(i.activities):
            db.add(m.InterventionActivity(intervention_id=itv(i.id), activity_id=act(a), phase="remediation", order=k))
        for k, a in enumerate(i.verification):
            db.add(m.InterventionActivity(intervention_id=itv(i.id), activity_id=act(a), phase="verification",
                                          order=k))

    act_ids = [act(a.id) for a in all_acts]
    for link in (m.ActivityCompetency, m.ActivityDiscriminates, m.WorkedSolutionStep, m.ExpectedField,
                 m.ActivityDomainPayload):
        _clear_links(db, link, link.activity_id, act_ids)
    for a in all_acts:
        for k, c in enumerate(a.competencies):
            db.add(m.ActivityCompetency(activity_id=act(a.id), competency_id=comp(c.id), role=c.role, order=k))
        for k, x in enumerate(a.discriminates):
            db.add(m.ActivityDiscriminates(activity_id=act(a.id), misconception_id=mis(x), order=k))
        for k, line in enumerate(a.worked_solution):
            db.add(m.WorkedSolutionStep(activity_id=act(a.id), order=k, line=line))
        for k, (key, val) in enumerate((a.expected.get("fields") or {}).items()):
            db.add(m.ExpectedField(activity_id=act(a.id), key=key, value=str(val), order=k))
        if a.figure is not None:  # fenêtre « Figure » (app/figures), commune à tous les moteurs
            db.add(m.ActivityDomainPayload(activity_id=act(a.id), engine="figure",
                                           payload=a.figure.model_dump(exclude_none=True)))

    mt_ids = [up.id(m.Method, x) for x in pack.methods]
    _clear_links(db, m.MethodCompetency, m.MethodCompetency.method_id, mt_ids)
    for mt in pack.methods.values():
        for k, c in enumerate(mt.competencies):
            db.add(m.MethodCompetency(method_id=up.id(m.Method, mt.id), competency_id=comp(c), order=k))

    asm_ids = [up.id(m.Assessment, x) for x in pack.assessments]
    if asm_ids:
        item_ids = list(db.scalars(select(m.AssessmentItem.id).where(m.AssessmentItem.assessment_id.in_(asm_ids))))
        _clear_links(db, m.RubricCriterion, m.RubricCriterion.item_id, item_ids)
        _clear_links(db, m.AssessmentItem, m.AssessmentItem.assessment_id, asm_ids)
    db.flush()
    for asm in pack.assessments.values():
        for k, it in enumerate(asm.items):
            item = m.AssessmentItem(assessment_id=up.id(m.Assessment, asm.id), order=k, points=it.points,
                                    activity_id=act(it.id))
            db.add(item)
            db.flush()
            for j, r in enumerate(it.rubric):
                db.add(m.RubricCriterion(item_id=item.id, order=j, points=r.get("points", 0),
                                         text=r.get("criterion", "")))


def _load_policy(db: Session, pack_row: m.ChapterPack, policy: s.MasteryPolicy) -> None:
    row = db.scalar(select(m.MasteryPolicy).where(m.MasteryPolicy.pack_id == pack_row.id,
                                                  m.MasteryPolicy.version == policy.version))
    rules = policy.model_dump(exclude={"version", "evidence_weights", "window"})
    if row is None:
        db.add(m.MasteryPolicy(pack_id=pack_row.id, version=policy.version, evidence_weights=policy.evidence_weights,
                               window=policy.window, rules=rules))
    else:
        row.evidence_weights, row.window, row.rules = policy.evidence_weights, policy.window, rules


def _load_course_resource(db: Session, pack_row: m.ChapterPack, pack: s.Pack) -> None:
    """Le cours du pack devient une ressource de référence, découpée par titres (cible des provenances)."""
    if not pack.course_markdown:
        return
    code = f"{pack_row.code}:course"
    res = db.scalar(select(m.Resource).where(m.Resource.code == code))
    text = pack.course_markdown
    checksum = hashlib.sha256(text.encode()).hexdigest()
    if res is None:
        res = m.Resource(code=code, pack_id=pack_row.id, title=f"Cours de référence — {pack_row.title}",
                         mime_type="text/markdown", file_uri=f"pack://{pack_row.code}/course.md",
                         processing_status="validated", uploaded_at=datetime.now(UTC))
        db.add(res)
        db.flush()
    elif res.checksum == checksum:
        return
    res.checksum = checksum
    db.execute(delete(m.ResourceChunk).where(m.ResourceChunk.resource_id == res.id))
    for k, (kind, anchor, chunk) in enumerate(split_markdown(text)):
        db.add(m.ResourceChunk(resource_id=res.id, order=k, kind=kind, anchor=anchor, text=chunk))
    db.flush()
    # Plongements pour la recherche dans le cours (RAG). Tolérant : sans modèle, on indexera plus tard
    # (`python -m app.cli index-resources`).
    from app.ai.embeddings import get_embedder
    from app.services.indexing import try_index_resource

    try_index_resource(db, res, get_embedder())


def split_markdown(text: str) -> list[tuple[str, str | None, str]]:
    """Découpe simple d'un document Markdown en blocs (titres et paragraphes)."""
    out: list[tuple[str, str | None, str]] = []
    anchor = None
    buf: list[str] = []

    def flush():
        if buf and "".join(buf).strip():
            body = "\n".join(buf).strip()
            kind = "list" if body.lstrip().startswith(("-", "*", "1.")) else (
                "table" if body.lstrip().startswith("|") else "paragraph")
            out.append((kind, anchor, body))
        buf.clear()

    for line in text.splitlines():
        if line.startswith("#"):
            flush()
            title = line.lstrip("#").strip()
            explicit = re.search(r"\s*\{#([^}\s]+)\}\s*$", title)
            if explicit:  # « ## 2. Transformer une équation {#2-transformations} » : l'ancre est donnée
                title, anchor = title[:explicit.start()].strip(), explicit.group(1)
            else:
                anchor = _slug(title)
            out.append(("heading", anchor, title))
        elif not line.strip():
            flush()
        else:
            buf.append(line)
    flush()
    return out


def _slug(title: str) -> str:
    import re
    import unicodedata

    t = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


# --------------------------------------------------------------------------- base -> domaine
def pack_from_db(db: Session, pack_code: str) -> s.Pack:
    """Reconstruit le Pack du domaine à partir de la base (objets non rejetés)."""
    p = db.scalar(select(m.ChapterPack).where(m.ChapterPack.code == pack_code))
    if p is None:
        raise LookupError(f"Pack inconnu : {pack_code}")

    def rows(model):
        return list(db.scalars(select(model).where(model.pack_id == p.id, model.validation_status != "rejected")
                               .order_by(model.code)))

    concepts, comps, pres = rows(m.Concept), rows(m.Competency), rows(m.Prerequisite)
    miscs, intvs, acts, asms = rows(m.Misconception), rows(m.Intervention), rows(m.Activity), rows(m.Assessment)
    methods = sorted(rows(m.Method), key=lambda r: (r.order, r.code))
    hints = rows(m.HintLadder)
    code = {r.id: r.code for r in [*concepts, *comps, *pres, *miscs, *intvs, *acts, *asms, *methods]}

    def links(model, key_col, val_col, order_col=None):
        q = select(model)
        if order_col is not None:
            q = q.order_by(order_col)
        out: dict[uuid.UUID, list] = {}
        for r in db.scalars(q):
            if getattr(r, key_col) in code:
                out.setdefault(getattr(r, key_col), []).append(r if val_col is None else getattr(r, val_col))
        return out

    crit = links(m.CompetencyCriterion, "competency_id", "text", m.CompetencyCriterion.order)
    c_conc = links(m.CompetencyConcept, "competency_id", "concept_id")
    c_req = links(m.CompetencyRequirement, "competency_id", "required_id")
    c_pre = links(m.CompetencyPrerequisite, "competency_id", "prerequisite_id")
    indic = links(m.PrerequisiteIndicator, "prerequisite_id", "text", m.PrerequisiteIndicator.order)
    m_comp = links(m.MisconceptionCompetency, "misconception_id", "competency_id")
    m_det = links(m.MisconceptionDetector, "misconception_id", None, m.MisconceptionDetector.order)
    m_int = links(m.MisconceptionIntervention, "misconception_id", "intervention_id", m.MisconceptionIntervention.order)
    m_pre = links(m.MisconceptionPrerequisite, "misconception_id", "prerequisite_id")
    i_tgt = links(m.InterventionTarget, "intervention_id", "misconception_id")
    i_act = links(m.InterventionActivity, "intervention_id", None, m.InterventionActivity.order)
    a_comp = links(m.ActivityCompetency, "activity_id", None, m.ActivityCompetency.order)
    a_disc = links(m.ActivityDiscriminates, "activity_id", "misconception_id", m.ActivityDiscriminates.order)
    a_ws = links(m.WorkedSolutionStep, "activity_id", "line", m.WorkedSolutionStep.order)
    a_fld = links(m.ExpectedField, "activity_id", None, m.ExpectedField.order)
    a_fig = {x.activity_id: x.payload for x in db.scalars(select(m.ActivityDomainPayload)
                                                           .where(m.ActivityDomainPayload.engine == "figure"))}
    mt_comp = links(m.MethodCompetency, "method_id", "competency_id", m.MethodCompetency.order)
    codes = lambda ids: [code[i] for i in ids if i in code]  # noqa: E731

    def detector(d: m.MisconceptionDetector) -> s.Detector:
        key = "mutation" if d.type in ("step_mutation", "answer_signature") else "rule"
        return s.Detector(type=d.type, **{key: d.rule}, **(d.params or {}))

    def activity(a: m.Activity, extra: dict | None = None) -> s.Activity:
        math = {k: v for k, v in {"relation": a.math_relation, "candidate": a.math_candidate,
                                  "claim": a.math_claim}.items() if v is not None}
        exp: dict[str, Any] = {}
        if a.expected_solution is not None:
            exp["solution"] = a.expected_solution
        if a.expected_number_line_bound is not None:
            exp["number_line"] = {"bound": a.expected_number_line_bound, "closed": a.expected_number_line_closed,
                                  "side": a.expected_number_line_side}
        if a.expected_boolean is not None:
            exp["boolean"] = a.expected_boolean
        if a.expected_justification is not None:
            exp["justification"] = a.expected_justification
        if a.context_answer is not None:
            exp["context_answer"], exp["context_rule"] = a.context_answer, a.context_rule
        if a.id in a_fld:
            exp["fields"] = {f.key: f.value for f in a_fld[a.id]}
        return s.Activity(
            id=a.code, title=a.title, type=a.type, statement=a.statement, math=math, expected=exp,
            worked_solution=a_ws.get(a.id, []),
            competencies=[s.CompetencyLink(id=code[x.competency_id], role=x.role) for x in a_comp.get(a.id, [])
                          if x.competency_id in code],
            difficulty=a.difficulty, role=a.role, discriminates=codes(a_disc.get(a.id, [])),
            input_mode=a.input_mode, prerequisite=code.get(a.prerequisite_id) if a.prerequisite_id else None,
            figure=a_fig.get(a.id), **(extra or {}))

    items_by_asm: dict[uuid.UUID, list[m.AssessmentItem]] = {}
    for it in db.scalars(select(m.AssessmentItem).order_by(m.AssessmentItem.order)):
        items_by_asm.setdefault(it.assessment_id, []).append(it)
    rubric: dict[uuid.UUID, list[dict]] = {}
    for r in db.scalars(select(m.RubricCriterion).order_by(m.RubricCriterion.order)):
        rubric.setdefault(r.item_id, []).append({"points": r.points, "criterion": r.text})
    act_by_id = {a.id: a for a in acts}

    assessments = {}
    for asm in asms:
        items = [activity(act_by_id[it.activity_id], {"points": it.points, "rubric": rubric.get(it.id, []),
                                                       "assessment_id": asm.code})
                 for it in items_by_asm.get(asm.id, []) if it.activity_id in act_by_id]
        assessments[asm.code] = s.Assessment(id=asm.code, title=asm.title, duration_min=asm.duration_min,
                                             total_points=asm.total_points, items=items)
    item_codes = {it.id for a in assessments.values() for it in a.items}

    policy_row = db.scalar(select(m.MasteryPolicy).where(m.MasteryPolicy.pack_id == p.id)
                           .order_by(m.MasteryPolicy.version.desc()).limit(1))
    policy = s.MasteryPolicy(version=policy_row.version, evidence_weights=policy_row.evidence_weights,
                             window=policy_row.window, **policy_row.rules)
    concept_rel = [s.ConceptRelation.model_validate({"from": code[r.from_id], "to": code[r.to_id], "type": r.type})
                   for r in db.scalars(select(m.ConceptRelation)) if r.from_id in code and r.to_id in code]

    return s.Pack(
        manifest=s.PackManifest(id=p.code, version=p.version, title=p.title, discipline=p.discipline,
                                level=p.level or {}, locale=p.locale,
                                domain_engine=s.DomainEngineRef.model_validate(p.domain_engine_config
                                                                               or {"id": p.domain_engine}),
                                files={}, validation_status=p.validation_status),
        concepts={c.code: s.Concept(id=c.code, label=c.label, definition=c.definition, source_ref=c.provenance_ref)
                  for c in concepts},
        concept_relations=concept_rel,
        prerequisites={x.code: s.Prerequisite(id=x.code, label=x.label, description=x.description,
                                              indicators=indic.get(x.id, []), level=x.level, capsule=x.capsule)
                       for x in pres},
        competencies={c.code: s.Competency(id=c.code, label=c.label, description=c.description,
                                           student_label=c.student_label,
                                           observable_criteria=crit.get(c.id, []),
                                           concepts=codes(c_conc.get(c.id, [])),
                                           prerequisites=codes(c_pre.get(c.id, [])),
                                           requires=codes(c_req.get(c.id, []))) for c in comps},
        misconceptions={x.code: s.Misconception(
            id=x.code, label=x.label, description=x.description,
            example={k: v for k, v in {"from": x.example_from, "to": x.example_to}.items() if v is not None},
            competencies=codes(m_comp.get(x.id, [])), detectors=[detector(d) for d in m_det.get(x.id, [])],
            likely_cause=x.likely_cause, interventions=codes(m_int.get(x.id, [])),
            related_prerequisites=codes(m_pre.get(x.id, []))) for x in miscs},
        interventions={i.code: s.Intervention(
            id=i.code, label=i.label, kind=i.kind, targets=codes(i_tgt.get(i.id, [])), priority=i.priority,
            duration_min=i.duration_min, explanation=i.explanation,
            activities=[code[x.activity_id] for x in i_act.get(i.id, []) if x.phase == "remediation"],
            verification=[code[x.activity_id] for x in i_act.get(i.id, []) if x.phase == "verification"],
            success_rule=i.success_rule) for i in intvs},
        activities={a.code: activity(a) for a in acts if a.code not in item_codes and a.role != "assessment"},
        assessments=assessments,
        policy=policy,
        methods={x.code: s.Method(id=x.code, kind=x.kind, label=x.label, competencies=codes(mt_comp.get(x.id, [])),
                                  summary=x.summary, steps=x.steps or [], tips=x.tips or [],
                                  examples=x.examples or [], source_ref=x.provenance_ref) for x in methods},
        hints={x.code: s.HintLadder(id=x.code, misconception=code.get(x.misconception_id),
                                    competency=code.get(x.competency_id), nudge=x.nudge,
                                    nudge_error=x.nudge_error, rule=x.rule, method=x.method_code,
                                    example=x.example, validation_status=x.validation_status) for x in hints
               if (x.misconception_id is None or x.misconception_id in code)
               and (x.competency_id is None or x.competency_id in code)},
    )
