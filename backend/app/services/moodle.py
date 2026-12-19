"""Après une note : NEORYS lit les notes de Moodle, repère les compétences du contrôle, propose une remédiation
ciblée et prévient l'élève dans Moodle sous la moyenne (docs/21-moodle.md).

Rien à faire pour le prof : les contrôles sont lus dans le carnet de notes de Moodle (service web
`gradereport_user_get_grade_items`, compte de service NEORYS), les compétences sont déduites du titre du contrôle
par rapprochement avec le référentiel du cours (le prof peut les corriger s'il le souhaite), et le message
« Retravaille ce contrôle avec ton tuteur » part tout seul (`core_message_send_instant_messages`).

Les examens blancs de NEORYS (lot S10) apparaissent aussi dans « Ta note », sans passer par Moodle.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.ai.embeddings import Embedder, EmbeddingUnavailable, LexicalEmbedder, cosine, get_embedder
from app.country_packs.loader import CountryPackError, get_pack
from app.services import lti
from app.tenancy import refs

MAX_COMPETENCIES = 2
"""Une remédiation courte et ciblée : deux compétences au plus."""


class MoodleError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


# --------------------------------------------------------------------------- barème du pays
@dataclass
class Scale:
    max: float
    pass_mark: float


def scale_of(db: Session, institution_id: uuid.UUID | None) -> Scale:
    inst = db.get(m.Institution, institution_id) if institution_id else None
    country = db.get(m.Country, inst.country) if inst else None
    try:
        g = get_pack((country.pack_code if country and country.pack_code else "generic").lower()).grading
    except CountryPackError:  # pack absent : barème sur 20, moyenne à 10
        return Scale(20.0, 10.0)
    top = g.max or (100.0 if g.scale == "percent" else 20.0)
    return Scale(top, g.pass_mark if g.pass_mark is not None else top / 2)


def on_scale(raw: float, low: float, high: float, scale: Scale) -> float:
    span = (high - low) or 1.0
    return round(max(0.0, min(1.0, (raw - low) / span)) * scale.max, 1)


def fmt(x: float) -> str:
    return f"{x:g}"


# --------------------------------------------------------------------------- services web Moodle
def _flatten(prefix: str, value: Any, out: dict[str, str]) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            _flatten(f"{prefix}[{k}]" if prefix else k, v, out)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _flatten(f"{prefix}[{i}]", v, out)
    else:
        out[prefix] = str(int(value) if isinstance(value, bool) else value)


def ws(p: m.LtiPlatform, function: str, **params: Any) -> Any:
    if p.ws_url == "demo:":  # Moodle simulé (CLI demo-moodle)
        from app.services import demo_moodle

        return _checked(function, demo_moodle.ws(function, params))
    if not p.ws_url or not p.ws_token:
        raise MoodleError("Le jeton du service web Moodle n'est pas renseigné (écran « Moodle »).", 409)
    data: dict[str, str] = {"wstoken": p.ws_token, "wsfunction": function, "moodlewsrestformat": "json"}
    _flatten("", params, data)
    try:
        with lti.http() as c:
            r = c.post(p.ws_url, data=data)
            r.raise_for_status()
            body = r.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise MoodleError(f"Moodle ne répond pas ({p.ws_url}).") from exc
    return _checked(function, body)


def _checked(function: str, body: Any) -> Any:
    if isinstance(body, dict) and body.get("exception"):
        raise MoodleError(f"Moodle a refusé {function} : {body.get('message') or body.get('errorcode')}")
    return body


# --------------------------------------------------------------------------- lecture des notes
def linked_courses(db: Session, p: m.LtiPlatform) -> list[tuple[m.Course, str]]:
    rows = db.execute(select(m.ExternalRef.object_id, m.ExternalRef.value)
                      .where(m.ExternalRef.system == lti.provider_of(p), m.ExternalRef.object_type == "course"))
    return [(c, v) for oid, v in rows if (c := db.get(m.Course, oid)) is not None]


def _students(db: Session, p: m.LtiPlatform, moodle_ids: list[str]) -> dict[str, m.User]:
    """Comptes NEORYS des élèves Moodle : lien fait au premier clic sur « Mon tuteur », sinon même identifiant
    de connexion (le lien est alors posé ici : l'élève n'a pas besoin d'avoir déjà ouvert NEORYS)."""
    provider = lti.provider_of(p)
    found = {s: db.get(m.User, uid) for s, uid in db.execute(
        select(m.ExternalIdentity.subject, m.ExternalIdentity.user_id)
        .where(m.ExternalIdentity.provider == provider, m.ExternalIdentity.subject.in_(moodle_ids)))}
    missing = [i for i in moodle_ids if i not in found]
    if missing:
        users = ws(p, "core_user_get_users_by_field", field="id", values=missing) or []
        for u in users:
            name = str(u.get("username") or "").lower()
            nu = db.scalar(select(m.User).where(m.User.institution_id == p.institution_id, m.User.username == name,
                                                m.User.role == "student", m.User.deleted_at.is_(None)))
            if nu is not None:
                db.add(m.ExternalIdentity(provider=provider, subject=str(u["id"]), user_id=nu.id))
                found[str(u["id"])] = nu
    return {k: v for k, v in found.items() if v is not None and v.role == "student"}


def sync(db: Session, p: m.LtiPlatform, embedder: Embedder | None = None, *, only: m.Course | None = None,
         now: datetime | None = None) -> dict[str, Any]:
    """Lit les notes des cours Moodle rattachés, déduit les compétences des nouveaux contrôles et prévient les
    élèves sous la moyenne. Idempotent : relancer ne crée ni note ni message en double."""
    now = now or datetime.now(UTC)
    scale = scale_of(db, p.institution_id)
    report = {"courses": 0, "items": 0, "grades": 0, "new": 0, "messages": 0, "errors": []}
    new_items: list[m.GradeItem] = []
    new_records: list[tuple[m.GradeRecord, m.GradeItem, m.Course]] = []
    for crs, ctx in linked_courses(db, p):
        if only is not None and crs.id != only.id:
            continue
        try:
            data = ws(p, "gradereport_user_get_grade_items", courseid=int(ctx) if ctx.isdigit() else ctx)
            usergrades = data.get("usergrades") or []
            students = _students(db, p, sorted({str(u["userid"]) for u in usergrades}))
        except MoodleError as exc:
            report["errors"].append(f"{crs.label} : {exc}")
            continue
        report["courses"] += 1
        for ug in usergrades:
            student = students.get(str(ug["userid"]))
            for gi in ug.get("gradeitems") or []:
                if gi.get("itemtype") in ("course", "category") or gi.get("graderaw") is None:
                    continue
                item = db.scalar(select(m.GradeItem).where(m.GradeItem.platform_id == p.id,
                                                           m.GradeItem.external_id == str(gi["id"])))
                if item is None:
                    item = m.GradeItem(platform_id=p.id, course_id=crs.id, external_id=str(gi["id"]),
                                       name=str(gi.get("itemname") or "Contrôle"), competencies=[])
                    db.add(item)
                    db.flush()
                    new_items.append(item)
                    report["items"] += 1
                item.name = str(gi.get("itemname") or item.name)
                if student is None:
                    continue
                low, high = float(gi.get("grademin") or 0), float(gi.get("grademax") or 20)
                score = on_scale(float(gi["graderaw"]), low, high, scale)
                rec = db.scalar(select(m.GradeRecord).where(m.GradeRecord.item_id == item.id,
                                                            m.GradeRecord.student_id == student.id))
                if rec is None:
                    rec = m.GradeRecord(item_id=item.id, student_id=student.id, score=score)
                    db.add(rec)
                    new_records.append((rec, item, crs))
                    report["new"] += 1
                rec.score, rec.raw = score, f"{fmt(float(gi['graderaw']))} / {fmt(high)}"
                stamp = gi.get("gradedategraded") or gi.get("gradedatesubmitted")
                rec.graded_at = datetime.fromtimestamp(int(stamp), UTC) if stamp else rec.graded_at or now
                report["grades"] += 1
    db.flush()
    # Tests Moodle préparés avec NEORYS : résultats lus question par question, compétence par compétence.
    from app.services import class_tests

    report["tests"] = {"attempts": 0, "results": 0, "traces": 0}
    for crs, ctx in linked_courses(db, p):
        if only is not None and crs.id != only.id:
            continue
        try:
            r = class_tests.read_results(db, p, crs, ctx, now=now)
        except (MoodleError, class_tests.ClassTestError) as exc:
            report["errors"].append(f"{crs.label} (tests) : {exc}")
            continue
        for k in report["tests"]:
            report["tests"][k] += r[k]
    if new_items:
        emb = embedder or get_embedder()
        for item in new_items:
            try:
                infer(db, item, emb)
            except EmbeddingUnavailable:  # modèle de plongement arrêté : rapprochement par les mots
                infer(db, item, LexicalEmbedder())
    # Espace Vie de classe : l'élève et ses parents voient la nouvelle note dans NEORYS (et par e-mail).
    from app.services import notifications

    report["notifications"] = sum(notifications.grade_published(db, rec, item, crs, scale.pass_mark, scale.max)
                                  for rec, item, crs in new_records)
    if p.send_messages:
        report["messages"] = notify(db, p, scale, report["errors"])
    p.last_sync_at, p.last_sync_report = now, report
    db.flush()
    return report


# --------------------------------------------------------------------------- compétences évaluées
def course_competencies(db: Session, course: m.Course) -> list[tuple[str, m.Competency, m.ChapterPack]]:
    rows = db.execute(select(m.Competency, m.ChapterPack).join(m.ChapterPack, m.ChapterPack.id == m.Competency.pack_id)
                      .join(m.CoursePack, m.CoursePack.pack_id == m.ChapterPack.id)
                      .where(m.CoursePack.course_id == course.id).order_by(m.ChapterPack.code, m.Competency.code))
    return [(f"{pk.code}/{c.code}", c, pk) for c, pk in rows]


def infer(db: Session, item: m.GradeItem, embedder: Embedder) -> list[str]:
    """Compétences du contrôle, déduites de son titre par rapprochement sémantique avec le référentiel des
    chapitres du cours. Ne touche jamais un choix du prof."""
    if item.competencies_source == "teacher":
        return item.competencies
    comps = course_competencies(db, db.get(m.Course, item.course_id))
    if not comps:
        item.competencies = []
        return []
    texts = [f"{pk.title}. {c.label}. {c.student_label or ''} {c.description}" for _, c, pk in comps]
    vecs = embedder.embed([item.name, *texts])
    scored = sorted(((cosine(vecs[0], v), key) for v, (key, _, _) in zip(vecs[1:], comps, strict=True)),
                    reverse=True)
    best = scored[0][0]
    item.competencies = [k for s, k in scored[:MAX_COMPETENCIES] if best > 0.05 and s >= best * 0.6]
    item.competencies_source = "auto"
    return item.competencies


def set_competencies(db: Session, item: m.GradeItem, keys: list[str], user: m.User) -> None:
    allowed = {k for k, _, _ in course_competencies(db, db.get(m.Course, item.course_id))}
    unknown = [k for k in keys if k not in allowed]
    if unknown:
        raise MoodleError("Compétence inconnue dans ce cours : " + ", ".join(unknown), 422)
    item.competencies = list(dict.fromkeys(keys))[:3]
    item.competencies_source, item.competencies_by = "teacher", user.id


# --------------------------------------------------------------------------- message Moodle
def message_text(item: m.GradeItem, rec: m.GradeRecord, scale: Scale, course_url: str) -> str:
    return (f"<p>Tu as eu {fmt(rec.score)}/{fmt(scale.max)} à « {item.name} ». Retravaille ce contrôle avec ton "
            f"tuteur : un parcours court t'attend sur les points à revoir.</p>"
            f"<p>Clique sur « Mon tuteur » dans <a href=\"{course_url}\">ton cours</a>.</p>")


def notify(db: Session, p: m.LtiPlatform, scale: Scale, errors: list[str]) -> int:
    """Prévient dans Moodle chaque élève sous la moyenne, une seule fois par contrôle."""
    provider = lti.provider_of(p)
    rows = db.execute(select(m.GradeRecord, m.GradeItem, m.ExternalIdentity.subject)
                      .join(m.GradeItem, m.GradeItem.id == m.GradeRecord.item_id)
                      .join(m.ExternalIdentity, (m.ExternalIdentity.user_id == m.GradeRecord.student_id)
                            & (m.ExternalIdentity.provider == provider))
                      .where(m.GradeItem.platform_id == p.id, m.GradeRecord.message_sent_at.is_(None),
                             m.GradeRecord.score < scale.pass_mark)).all()
    sent = 0
    for rec, item, moodle_id in rows:
        ctx = refs.value_of(db, provider, "course", item.course_id) or ""
        url = f"{p.issuer}/course/view.php?id={ctx}"
        try:
            ws(p, "core_message_send_instant_messages",
               messages=[{"touserid": int(moodle_id) if moodle_id.isdigit() else moodle_id,
                          "text": message_text(item, rec, scale, url), "textformat": 1}])
        except MoodleError as exc:
            errors.append(str(exc))
            break  # même cause pour les suivants : on réessaiera à la prochaine lecture
        rec.message_sent_at = datetime.now(UTC)
        sent += 1
    return sent


# --------------------------------------------------------------------------- « Ta note » et remédiation
def pending_for(db: Session, student: m.User, course: m.Course | None = None) -> m.GradeRecord | None:
    """Dernière note sous la moyenne dont la remédiation n'est pas terminée (le lancement depuis Moodle y mène)."""
    scale = scale_of(db, student.institution_id)
    q = select(m.GradeRecord).join(m.GradeItem, m.GradeItem.id == m.GradeRecord.item_id) \
        .where(m.GradeRecord.student_id == student.id, m.GradeRecord.score < scale.pass_mark,
               m.GradeRecord.remediation_done_at.is_(None))
    if course is not None:
        q = q.where(m.GradeItem.course_id == course.id)
    return db.scalar(q.order_by(m.GradeRecord.graded_at.desc().nulls_last()).limit(1))


def my_grades(db: Session, student: m.User) -> dict[str, Any]:
    from app.services import exams as xs

    scale = scale_of(db, student.institution_id)
    out = []
    for rec, item, crs in db.execute(
            select(m.GradeRecord, m.GradeItem, m.Course).join(m.GradeItem, m.GradeItem.id == m.GradeRecord.item_id)
            .join(m.Course, m.Course.id == m.GradeItem.course_id).where(m.GradeRecord.student_id == student.id)
            .order_by(m.GradeRecord.graded_at.desc().nulls_last()).limit(10)):
        out.append({"id": str(rec.id), "source": "moodle", "name": item.name, "course": crs.label,
                    "score": rec.score, "at": rec.graded_at, "below": rec.score < scale.pass_mark,
                    "done": rec.remediation_done_at is not None, "seen": rec.seen_at is not None})
    pack = xs.pack_of(xs.pack_code_of(db, student))
    mocks = select(m.ExamAttempt, m.ExamPaper).join(m.ExamPaper, m.ExamPaper.id == m.ExamAttempt.paper_id)
    for a, paper in db.execute(mocks.where(m.ExamAttempt.student_id == student.id, m.ExamAttempt.mode == "mock",
                                      m.ExamAttempt.submitted_at.is_not(None))
                               .order_by(m.ExamAttempt.submitted_at.desc()).limit(5)):
        note = xs.on_scale(pack, paper, a.score)
        if note is None:
            continue
        out.append({"id": str(a.id), "source": "exam", "name": paper.title, "course": None, "score": note,
                    "at": a.submitted_at, "below": note < scale.pass_mark, "done": True, "seen": True})
    out.sort(key=lambda g: g["at"] or datetime.min.replace(tzinfo=UTC), reverse=True)
    return {"max": scale.max, "pass_mark": scale.pass_mark, "grades": out}


def _record(db: Session, student: m.User, record_id: str) -> tuple[m.GradeRecord, m.GradeItem, m.Course]:
    try:
        rec = db.get(m.GradeRecord, uuid.UUID(record_id))
    except ValueError:
        rec = None
    if rec is None or rec.student_id != student.id:
        raise MoodleError("Note introuvable.", 404)
    item = db.get(m.GradeItem, rec.item_id)
    return rec, item, db.get(m.Course, item.course_id)


def _mastery(db: Session, student: m.User, course: m.Course) -> dict[uuid.UUID, str]:
    prof = db.scalar(select(m.StudentProfile).where(m.StudentProfile.student_id == student.id,
                                                    m.StudentProfile.course_id == course.id))
    if prof is None:
        return {}
    return dict(db.execute(select(m.CompetencyMastery.competency_id, m.CompetencyMastery.state)
                           .where(m.CompetencyMastery.profile_id == prof.id)).all())


def plan(db: Session, student: m.User, record_id: str, *, touch: bool = True) -> dict[str, Any]:
    """Accompagnement après un contrôle, centré sur les lacunes (services/remediation.py) : pour chaque
    compétence du contrôle qui pose problème (deux au plus), l'erreur type de l'élève, un entraînement puis une
    vérification comme au contrôle. Une étape est faite quand l'élève l'a réussie depuis la note ; tout le
    parcours réussi clôt la remédiation."""
    from app.api.common import course_pack_row, load_pack_cached
    from app.services import remediation as rem

    rec, item, crs = _record(db, student, record_id)
    scale = scale_of(db, student.institution_id)
    if touch and rec.seen_at is None:  # `touch=False` : lecture par un parent, rien n'est marqué
        rec.seen_at = datetime.now(UTC)
    work = course_pack_row(db, crs)
    pack = load_pack_cached(db, work)
    comps = {k: (c, pk) for k, c, pk in course_competencies(db, crs)}
    keys = [k for k in item.competencies if k in comps]
    mastery = _mastery(db, student, crs)
    states = {k: mastery.get(c.id, "not_observed") for k, (c, _) in comps.items()}
    if not keys:  # contrôle non relié au référentiel : les compétences les plus fragiles du chapitre en cours
        own = [k for k, (c, pk) in comps.items() if pk.id == work.id]
        keys = sorted(own, key=lambda k: rem.ORDER.get(states[k], 2))[:MAX_COMPETENCIES]
    weak, strong, contradicted = rem.gaps(keys, states)
    weak = weak[:MAX_COMPETENCIES]
    known = rem.student_misconceptions(db, student, crs)
    since = rec.graded_at or rec.created_at
    solved = set(db.scalars(
        select(m.Activity.code).join(m.LearningEvent, m.LearningEvent.activity_id == m.Activity.id)
        .join(m.ResponseAnalysis, m.ResponseAnalysis.event_id == m.LearningEvent.id)
        .where(m.LearningEvent.student_id == student.id, m.LearningEvent.course_id == crs.id,
               m.Activity.pack_id == work.id, m.LearningEvent.occurred_at >= since,
               m.ResponseAnalysis.core_correct.is_(True))))
    used: set[str] = set()
    parts = []
    for key in weak:
        comp, pk = comps[key]
        steps = []
        if pk.id == work.id:
            for s in rem.steps_for(pack, comp.code, states[key], known, used, contradicted=contradicted):
                s.pop("_misconception", None)
                steps.append({**s, "done": s["activity"] in solved})
        parts.append({"key": key, "label": comp.student_label or comp.label, "chapter": pk.title,
                      "chapter_code": pk.code, "state": states[key],
                      "focus": "contradicted" if contradicted else "weak",
                      "practice_here": pk.id == work.id, "steps": steps})
    strengths = [{"key": k, "label": comps[k][0].student_label or comps[k][0].label} for k in strong]
    all_steps = [s for p in parts for s in p["steps"]]
    if touch and all_steps and all(s["done"] for s in all_steps) and rec.remediation_done_at is None:
        rec.remediation_done_at = datetime.now(UTC)
        from app.services import notifications

        notifications.remediation_done(db, rec, item)
    db.flush()
    nxt = next((s for s in all_steps if not s["done"]), None)
    return {"id": str(rec.id), "mode": "after_test", "name": item.name,
            "course": {"code": crs.code, "label": crs.label},
            "score": rec.score, "max": scale.max, "pass_mark": scale.pass_mark, "below": rec.score < scale.pass_mark,
            "at": rec.graded_at, "competencies_by": item.competencies_source, "parts": parts,
            "strengths": strengths, "contradicted": contradicted,
            "next": {"activity": nxt["activity"], "kind": nxt["kind"], "title": nxt["title"]} if nxt else None,
            "done": rec.remediation_done_at is not None,
            "progress": {"done": sum(1 for s in all_steps if s["done"]), "total": len(all_steps)}}


# --------------------------------------------------------------------------- côté prof
def course_items(db: Session, course: m.Course) -> dict[str, Any]:
    scale = scale_of(db, course.institution_id)
    comps = course_competencies(db, course)
    items = []
    for item in db.scalars(select(m.GradeItem).where(m.GradeItem.course_id == course.id)
                           .order_by(m.GradeItem.created_at.desc())):
        recs = list(db.scalars(select(m.GradeRecord).where(m.GradeRecord.item_id == item.id)))
        below = [r for r in recs if r.score < scale.pass_mark]
        items.append({"id": str(item.id), "name": item.name, "competencies": item.competencies,
                      "source": item.competencies_source, "count": len(recs),
                      "average": round(sum(r.score for r in recs) / len(recs), 1) if recs else None,
                      "below": len(below), "messaged": sum(1 for r in below if r.message_sent_at),
                      "started": sum(1 for r in below if r.seen_at),
                      "done": sum(1 for r in below if r.remediation_done_at)})
    return {"max": scale.max, "pass_mark": scale.pass_mark, "items": items,
            "competencies": [{"key": k, "label": c.label, "chapter": pk.title} for k, c, pk in comps]}
