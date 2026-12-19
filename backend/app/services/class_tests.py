"""Contrôles préparés avec NEORYS, passés dans Moodle, analysés compétence par compétence (docs/29).

1. **Proposition** : le prof coche les compétences ; NEORYS propose des questions du chapitre de travail, deux par
   compétence en difficulté croissante, et dit pourquoi (élèves fragiles, erreur type fréquente dans la classe).
   Chaque question est un QCM : la bonne réponse et les réponses que produisent les erreurs types du pack
   (détecteurs `answer_signature`), donc un mauvais choix trahit une erreur précise.
2. **Modification** : retirer, remplacer, réordonner, changer les points, réécrire l'équation (la bonne réponse et
   les choix sont alors recalculés par SymPy).
3. **Validation** : la version validée est figée ; elle seule s'exporte (Moodle XML) et sert à l'analyse.
4. **Lecture des résultats** (avec la lecture des notes, `moodle.sync`) : pour chaque tentative terminée d'un test
   Moodle du cours, la correction question par question. Une question est reconnue à sa ligne « Réf. NEORYS ».
   Chaque résultat net devient une trace « réponse finale seule » analysée par le moteur comme un exercice.

Rien n'est installé ni modifié dans Moodle : l'import du fichier est fait par le prof, la lecture passe par trois
services web standard (`mod_quiz_get_quizzes_by_courses`, `mod_quiz_get_user_attempts`,
`mod_quiz_get_attempt_review`).
"""
from __future__ import annotations

import html
import re
import secrets
import uuid
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.api.common import course_pack_row, load_pack_cached, pick_session, sessions_of, students_of

QUESTION_TYPES = ("equation", "inequation")
"""Questions qui se corrigent par la seule réponse finale, avec des choix tirés des erreurs types."""
PER_COMPETENCY = 2
MAX_COMPETENCIES = 4
MAX_CHOICES = 4
RIGHT, WRONG = 0.8, 0.5
"""Seuils de preuve : juste à partir de 80 % des points, faux sous 50 % ; entre les deux, aucune trace."""
REF_RE = re.compile(r"R[ée]f\.\s*NEORYS\s+([A-Z0-9]{4,8})-(Q\d{1,3})")


class ClassTestError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


# --------------------------------------------------------------------------- outils du moteur algébrique
def _algebra():
    from app.domain_engines.algebra_linear import engine as alg

    return alg


def _pack_and_engine(db: Session, course: m.Course):
    from app.domain_engines import engine_for

    pack_row = course_pack_row(db, course)
    pack = load_pack_cached(db, pack_row)
    if not pack.manifest.domain_engine.id.startswith("algebra."):
        raise ClassTestError("La préparation de contrôles Moodle est disponible pour les chapitres d'algèbre "
                             "(équations, inéquations).", 409)
    return pack_row, pack, engine_for(pack)


def pretty(relation: str) -> str:
    """« 3*x + 5 = 20 » -> « 3x + 5 = 20 » (ce que l'élève lit)."""
    s = re.sub(r"(\d)\s*\*\s*(?=[x(])", r"\1", relation)
    s = s.replace(">=", "≥").replace("<=", "≤").replace("*", " × ")
    return re.sub(r"\s+", " ", s).strip()


def build_question(pack, engine, act, relation: str | None = None) -> dict[str, Any]:
    """Énoncé, bonne réponse et choix d'une question, recalculés par SymPy à partir de l'équation."""
    alg = _algebra()
    rel = relation if relation is not None else act.math["relation"]
    try:
        target = alg.solset(alg.parse_rel(rel))
    except Exception as exc:  # noqa: BLE001 - équation illisible saisie par le prof
        raise ClassTestError(f"Équation illisible : « {rel} ».") from exc
    if relation is not None:
        act = act.model_copy(update={"math": {**act.math, "relation": rel}})
    kit = engine.light_kit(act, pack.misconceptions_for(act)) or {}
    correct = alg.show(target)
    choices = [{"text": correct, "correct": True, "misconception": None}]
    for code, text in (kit.get("_samples") or {}).items():
        if len(choices) >= MAX_CHOICES:
            break
        if text and all(c["text"] != text for c in choices):
            choices.append({"text": text, "correct": False, "misconception": None if code == "_wrong" else code})
    if len(choices) < 2:
        raise ClassTestError(f"Impossible de proposer des choix pour « {pretty(rel)} ».")
    noun = "l'inéquation" if act.type == "inequation" else "l'équation"
    return {"activity": act.id, "relation": rel, "statement": f"Résoudre {noun} {pretty(rel)}.",
            "answer": correct, "choices": choices}


def _candidates(pack, competency: str) -> list:
    acts = [a for a in pack.activities.values()
            if a.type in QUESTION_TYPES and not a.prerequisite and a.math.get("relation")
            and any(c.id == competency and c.role == "main" for c in a.competencies)]
    return sorted(acts, key=lambda a: (a.difficulty or 2, a.id))


# --------------------------------------------------------------------------- la classe, pour argumenter
def class_snapshot(db: Session, course: m.Course, pack_row: m.ChapterPack) -> dict[str, Any]:
    """Nombre d'élèves fragiles (ou pas encore observés) par compétence, erreurs types ouvertes dans la classe."""
    students = students_of(db, course)
    ids = [s.id for s in students]
    comp_code = dict(db.execute(select(m.Competency.id, m.Competency.code)
                                .where(m.Competency.pack_id == pack_row.id)).all())
    weak: Counter[str] = Counter()
    seen: Counter[str] = Counter()
    if ids:
        rows = db.execute(select(m.CompetencyMastery.competency_id, m.CompetencyMastery.state)
                          .join(m.StudentProfile, m.StudentProfile.id == m.CompetencyMastery.profile_id)
                          .where(m.StudentProfile.course_id == course.id, m.StudentProfile.student_id.in_(ids),
                                 m.StudentProfile.pack_id == pack_row.id))
        for cid, state in rows:
            code = comp_code.get(cid)
            if code:
                seen[code] += 1
                if state in ("fragile", "not_observed"):
                    weak[code] += 1
    mis: Counter[str] = Counter()
    if ids:
        mcode = dict(db.execute(select(m.Misconception.id, m.Misconception.code)
                                .where(m.Misconception.pack_id == pack_row.id)).all())
        for (mid,) in db.execute(select(m.Diagnostic.misconception_id).where(
                m.Diagnostic.course_id == course.id, m.Diagnostic.student_id.in_(ids),
                m.Diagnostic.status.in_(("open", "confirmed", "resolving")))):
            if mid in mcode:
                mis[mcode[mid]] += 1
    return {"students": len(students),
            "weak": {c: weak[c] + max(0, len(students) - seen[c]) for c in comp_code.values()},
            "misconceptions": dict(mis)}


def _reason(pack, act, competency: str, snap: dict[str, Any]) -> str:
    n, k = snap["students"], snap["weak"].get(competency, 0)
    parts = [f"{k} élève{'s' if k > 1 else ''} sur {n} {'sont' if k > 1 else 'est'} fragile{'s' if k > 1 else ''} "
             f"ou pas encore observé{'s' if k > 1 else ''} sur {competency}."] if n else []
    frequent = sorted((c for c in act.discriminates if snap["misconceptions"].get(c)),
                      key=lambda c: -snap["misconceptions"][c])
    if frequent:
        c = frequent[0]
        parts.append(f"Repère une erreur fréquente dans la classe ({snap['misconceptions'][c]} élève"
                     f"{'s' if snap['misconceptions'][c] > 1 else ''}) : {pack.misconceptions[c].label.lower()}.")
    elif act.discriminates:
        parts.append("Ses mauvaises réponses trahissent une erreur type : "
                     f"{pack.misconceptions[act.discriminates[0]].label.lower()}.")
    parts.append(f"Difficulté {act.difficulty or 2} sur 3.")
    return " ".join(parts)


# --------------------------------------------------------------------------- proposition et modification
def _new_ref(db: Session) -> str:
    while True:
        ref = "".join(secrets.choice("ABCDEFGHJKMNPQRSTUVWXYZ23456789") for _ in range(5))
        if db.scalar(select(m.ClassTest.id).where(m.ClassTest.ref == ref)) is None:
            return ref


def propose(db: Session, course: m.Course, competencies: list[str], user: m.User, title: str | None = None,
            per_competency: int = PER_COMPETENCY) -> m.ClassTest:
    pack_row, pack, engine = _pack_and_engine(db, course)
    comps = list(dict.fromkeys(competencies))[:MAX_COMPETENCIES]
    unknown = [c for c in comps if c not in pack.competencies]
    if not comps or unknown:
        raise ClassTestError("Choisis au moins une compétence du chapitre." if not comps else
                             "Compétence inconnue dans ce chapitre : " + ", ".join(unknown))
    snap = class_snapshot(db, course, pack_row)
    questions: list[dict[str, Any]] = []
    used: set[str] = set()
    for comp in comps:
        cands = [a for a in _candidates(pack, comp) if a.id not in used]
        # Une erreur fréquente dans la classe passe en premier, puis la difficulté croissante.
        cands.sort(key=lambda a: (-max((snap["misconceptions"].get(c, 0) for c in a.discriminates), default=0),
                                  a.difficulty or 2))
        picked = sorted(cands[:per_competency], key=lambda a: (a.difficulty or 2, a.id))
        for act in picked:
            try:
                q = build_question(pack, engine, act)
            except ClassTestError:
                continue
            used.add(act.id)
            questions.append(q | {"competency": comp, "points": 2.0, "reason": _reason(pack, act, comp, snap)})
    if not questions:
        raise ClassTestError("Aucune question de réponse finale n'est disponible pour ces compétences.", 409)
    t = m.ClassTest(institution_id=course.institution_id, course_id=course.id, pack_id=pack_row.id,
                    ref=_new_ref(db), title=title or f"Contrôle — {', '.join(comps)}", competencies=comps,
                    questions=_numbered(questions), status="draft", created_by=user.id)
    db.add(t)
    db.flush()
    return t


def _numbered(questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [q | {"id": f"Q{i}"} for i, q in enumerate(questions, start=1)]


def alternatives(db: Session, t: m.ClassTest, competency: str) -> list[dict[str, Any]]:
    """Questions de remplacement sur la même compétence (celles du pack qui ne sont pas déjà dans le contrôle)."""
    course = db.get(m.Course, t.course_id)
    pack_row, pack, engine = _pack_and_engine(db, course)
    snap = class_snapshot(db, course, pack_row)
    taken = {q["activity"] for q in t.questions}
    out = []
    for act in _candidates(pack, competency):
        if act.id in taken:
            continue
        try:
            q = build_question(pack, engine, act)
        except ClassTestError:
            continue
        out.append(q | {"competency": competency, "points": 2.0, "reason": _reason(pack, act, competency, snap)})
    return out


def update(db: Session, t: m.ClassTest, title: str | None, questions: list[dict[str, Any]]) -> m.ClassTest:
    """Version modifiée par le prof : ordre, points, questions retirées ou remplacées, équation réécrite."""
    if t.status != "draft":
        raise ClassTestError("Ce contrôle est validé : il ne se modifie plus. Duplique-le pour en faire un autre.", 409)
    course = db.get(m.Course, t.course_id)
    _, pack, engine = _pack_and_engine(db, course)
    previous = {q["activity"]: q for q in t.questions}
    out = []
    for q in questions:
        act = pack.activities.get(str(q.get("activity")))
        if act is None or act.type not in QUESTION_TYPES:
            raise ClassTestError(f"Question inconnue : {q.get('activity')}.")
        comp = str(q.get("competency") or "")
        if comp not in {c.id for c in act.competencies}:
            raise ClassTestError(f"La question {act.id} n'évalue pas la compétence {comp}.")
        points = float(q.get("points") or 0)
        if not 0 < points <= 20:
            raise ClassTestError("Les points d'une question vont de 0,5 à 20.")
        rel = str(q.get("relation") or act.math["relation"])
        old = previous.get(act.id)
        if old and old.get("relation") == rel:
            built = {k: old[k] for k in ("activity", "relation", "statement", "answer", "choices")}
        else:
            built = build_question(pack, engine, act, rel)
        reason = old.get("reason") if old else str(q.get("reason") or "")
        out.append(built | {"competency": comp, "points": points, "reason": reason,
                            "edited": bool(old and old.get("edited")) or rel != act.math["relation"]})
    if not out:
        raise ClassTestError("Un contrôle contient au moins une question.")
    if title is not None and title.strip():
        t.title = title.strip()[:300]
    t.questions = _numbered(out)
    t.competencies = list(dict.fromkeys(q["competency"] for q in out))
    db.flush()
    return t


def validate(db: Session, t: m.ClassTest, user: m.User) -> m.ClassTest:
    if t.status == "validated":
        return t
    t.status, t.validated_at, t.validated_by = "validated", datetime.now(UTC), user.id
    db.flush()
    return t


# --------------------------------------------------------------------------- export Moodle XML
def _text(parent: ET.Element, tag: str, value: str, **attrs: str) -> ET.Element:
    el = ET.SubElement(parent, tag, attrs)
    ET.SubElement(el, "text").text = value
    return el


def ref_line(t: m.ClassTest, q: dict[str, Any]) -> str:
    return f"Réf. NEORYS {t.ref}-{q['id']} · {q['competency']}"


def moodle_xml(t: m.ClassTest) -> bytes:
    """Fichier à importer dans la banque de questions du cours Moodle (format « Moodle XML »).

    Chaque question porte trois repères : l'étiquette de sa compétence (`neorys-C2`, pour tirer des questions au
    hasard par compétence dans Moodle), son identifiant (`NEORYS-<réf>-Q1`) et la ligne « Réf. NEORYS » en fin
    d'énoncé, qui la fait reconnaître à la lecture des résultats même si le prof la renomme."""
    if t.status != "validated":
        raise ClassTestError("Valide d'abord le contrôle : seule la version validée s'installe dans Moodle.", 409)
    quiz = ET.Element("quiz")
    cat = ET.SubElement(quiz, "question", {"type": "category"})
    _text(cat, "category", f"$course$/top/NEORYS/{t.title} ({t.ref})")
    _text(cat, "info", "Questions préparées avec NEORYS et validées par le professeur.", format="html")
    for q in t.questions:
        el = ET.SubElement(quiz, "question", {"type": "multichoice"})
        _text(el, "name", f"{q['id']} · {q['competency']} · {q['statement']}"[:250])
        body = (f"<p>{html.escape(q['statement'])}</p>"
                f"<p><small>{html.escape(ref_line(t, q))}</small></p>")
        _text(el, "questiontext", body, format="html")
        _text(el, "generalfeedback", "", format="html")
        ET.SubElement(el, "defaultgrade").text = f"{q['points']:g}"
        ET.SubElement(el, "penalty").text = "0"
        ET.SubElement(el, "hidden").text = "0"
        ET.SubElement(el, "idnumber").text = f"NEORYS-{t.ref}-{q['id']}"
        ET.SubElement(el, "single").text = "true"
        ET.SubElement(el, "shuffleanswers").text = "true"
        ET.SubElement(el, "answernumbering").text = "abc"
        ET.SubElement(el, "showstandardinstruction").text = "0"
        for tag in ("correctfeedback", "partiallycorrectfeedback", "incorrectfeedback"):
            _text(el, tag, "", format="html")
        for c in q["choices"]:
            a = _text(el, "answer", html.escape(c["text"]), fraction="100" if c["correct"] else "0", format="html")
            _text(a, "feedback", "", format="html")
        tags = ET.SubElement(el, "tags")
        for tag in ("neorys", f"neorys-{q['competency']}"):
            _text(tags, "tag", tag)
    ET.indent(quiz)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(quiz, encoding="utf-8")


# --------------------------------------------------------------------------- lecture de la correction Moodle
_TAG_RE = re.compile(r"<[^>]+>")


def _plain(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG_RE.sub(" ", fragment))).strip()


def _attr(tag: str, name: str) -> str | None:
    found = re.search(rf'\b{name}\s*=\s*"([^"]*)"', tag)
    return html.unescape(found.group(1)) if found else None


def chosen_answer(question_html: str) -> str | None:
    """Texte du choix coché dans la correction d'un QCM Moodle (rendu de qtype_multichoice)."""
    for tag in re.findall(r"<input\b[^>]*>", question_html):
        if _attr(tag, "type") != "radio" or _attr(tag, "checked") is None or _attr(tag, "value") == "-1":
            continue
        ident = _attr(tag, "id")
        if not ident:
            continue
        pos = question_html.find(f'id="{ident}_label"')
        if pos < 0:
            continue
        block = re.search(r'class="flex-fill[^"]*"[^>]*>(.*?)</div>', question_html[pos:], re.S)
        if block:
            return _plain(block.group(1))
    return None


def _number(raw: Any) -> float | None:
    if raw is None:
        return None
    try:
        return float(str(raw).replace("\u202f", "").replace(" ", "").replace(",", "."))
    except ValueError:
        return None


def parse_review(review: dict[str, Any]) -> list[dict[str, Any]]:
    """Questions NEORYS reconnues dans la correction d'une tentative : repère, fraction des points, choix."""
    out = []
    for q in review.get("questions") or []:
        body = q.get("html") or ""
        found = REF_RE.search(_plain(body))
        if not found:
            continue
        mark, top = _number(q.get("mark")), _number(q.get("maxmark"))
        fraction = None if mark is None or not top else max(0.0, min(1.0, mark / top))
        out.append({"ref": found.group(1), "question": found.group(2), "fraction": fraction,
                    "choice": chosen_answer(body), "slot": q.get("slot")})
    return out


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s).replace(">=", "≥").replace("<=", "≤").lower()


def read_results(db: Session, p: m.LtiPlatform, course: m.Course, context: str, *,
                 now: datetime | None = None) -> dict[str, int]:
    """Lit les tests Moodle du cours et transforme chaque résultat de question NEORYS en trace d'apprentissage.
    Idempotent : une tentative déjà lue ne crée rien. Un test dont la date de fin n'est pas passée attend."""
    from app.services import lti, xapi
    from app.services.moodle import ws
    from app.services.pipeline import recompute_student

    now = now or datetime.now(UTC)
    report = {"quizzes": 0, "attempts": 0, "results": 0, "traces": 0, "unknown": 0}
    tests = {t.ref: t for t in db.scalars(select(m.ClassTest).where(m.ClassTest.course_id == course.id,
                                                                    m.ClassTest.status == "validated"))}
    if not tests:
        return report
    provider = lti.provider_of(p)
    members = {s.id: s for s in students_of(db, course)}
    moodle_ids = {sub: members[uid] for sub, uid in db.execute(
        select(m.ExternalIdentity.subject, m.ExternalIdentity.user_id)
        .where(m.ExternalIdentity.provider == provider, m.ExternalIdentity.user_id.in_(list(members))))}
    if not moodle_ids:
        return report
    seen = set(db.scalars(select(m.ClassTestResult.attempt).where(
        m.ClassTestResult.test_id.in_([t.id for t in tests.values()]))))
    cid = int(context) if context.isdigit() else context
    quizzes = (ws(p, "mod_quiz_get_quizzes_by_courses", courseids=[cid]) or {}).get("quizzes") or []
    pack_row = course_pack_row(db, course)
    pack = load_pack_cached(db, pack_row)
    act_ids = dict(db.execute(select(m.Activity.code, m.Activity.id).where(m.Activity.pack_id == pack_row.id)).all())
    sess, _ = pick_session(sessions_of(db, course), None)
    touched: dict[uuid.UUID, list[m.LearningEvent]] = {}
    for quiz in quizzes:
        close = int(quiz.get("timeclose") or 0)
        if close and close > now.timestamp():
            continue  # la classe passe encore le test : on lira après la date de fin
        report["quizzes"] += 1
        for sub, student in moodle_ids.items():
            uid = int(sub) if sub.isdigit() else sub
            attempts = (ws(p, "mod_quiz_get_user_attempts", quizid=quiz["id"], userid=uid, status="finished")
                        or {}).get("attempts") or []
            for att in attempts:
                aid = str(att["id"])
                if aid in seen or att.get("state", "finished") != "finished":
                    continue
                seen.add(aid)
                report["attempts"] += 1
                review = ws(p, "mod_quiz_get_attempt_review", attemptid=att["id"])
                at = datetime.fromtimestamp(int(att.get("timefinish") or now.timestamp()), UTC)
                for r in parse_review(review):
                    t = tests.get(r["ref"])
                    q = next((x for x in t.questions if x["id"] == r["question"]), None) if t else None
                    if t is None or q is None:
                        report["unknown"] += 1
                        continue
                    if t.moodle_quiz_id is None:
                        t.moodle_quiz_id, t.moodle_quiz_name = str(quiz["id"]), str(quiz.get("name") or "")[:300]
                    choice = next((c for c in q["choices"] if r["choice"] and _norm(c["text"]) == _norm(r["choice"])),
                                  None)
                    res = m.ClassTestResult(institution_id=t.institution_id, test_id=t.id, student_id=student.id,
                                            attempt=aid, question=q["id"], competency=q["competency"],
                                            fraction=r["fraction"], choice=choice["text"] if choice else None,
                                            misconception=choice["misconception"] if choice else None,
                                            answered_at=at)
                    db.add(res)
                    report["results"] += 1
                    ev = _trace(db, res, q, choice, course, sess, act_ids, at)
                    if ev is not None:
                        touched.setdefault(student.id, []).append(ev)
                        report["traces"] += 1
    for t in tests.values():
        t.last_read_at = now
    db.flush()
    for sid, events in touched.items():
        recompute_student(db, sid, course.id, pack)
        for ev in events:
            xapi.record_event(db, ev)
    db.flush()
    return report


def _trace(db: Session, res: m.ClassTestResult, q: dict[str, Any], choice: dict[str, Any] | None,
           course: m.Course, sess: m.LearningSession | None, act_ids: dict[str, uuid.UUID],
           at: datetime) -> m.LearningEvent | None:
    """Trace « réponse finale seule » : le choix de l'élève, analysé par le moteur comme une réponse d'exercice
    (preuve sur la compétence, erreur type si ce choix en est la signature). Entre 50 et 80 % des points, ou
    sans note, le résultat est gardé mais ne compte pas comme preuve."""
    if sess is None or res.fraction is None or q["activity"] not in act_ids or q.get("edited"):
        return None  # équation réécrite par le prof : le moteur ne connaît pas cette variante
    if res.fraction >= RIGHT:
        answer, source = q["answer"], "choice" if choice else "score"
    elif res.fraction < WRONG:
        if choice is not None and not choice["correct"]:
            answer, source = choice["text"], "choice"
        else:  # réponse fausse sans choix lisible : une mauvaise réponse sans erreur type
            generic = next((c for c in q["choices"] if not c["correct"] and not c["misconception"]), None)
            if generic is None:
                return None
            answer, source = generic["text"], "score"
    else:
        return None
    ev = m.LearningEvent(student_id=res.student_id, course_id=course.id, session_id=sess.id,
                         activity_id=act_ids[q["activity"]], occurred_at=at, input_mode="final", final_answer=answer,
                         client_meta={"source": "moodle_quiz", "test": str(res.test_id), "question": q["id"],
                                      "attempt": res.attempt, "answer_from": source})
    db.add(ev)
    db.flush()
    res.event_id = ev.id
    return ev


# --------------------------------------------------------------------------- vues
def out(t: m.ClassTest, *, with_answers: bool = True) -> dict[str, Any]:
    qs = t.questions if with_answers else [{k: v for k, v in q.items() if k not in ("answer", "choices")}
                                           for q in t.questions]
    return {"id": str(t.id), "ref": t.ref, "title": t.title, "status": t.status, "competencies": t.competencies,
            "questions": qs, "points": sum(q["points"] for q in t.questions),
            "validated_at": t.validated_at, "moodle_quiz": t.moodle_quiz_name, "last_read_at": t.last_read_at}


def results(db: Session, t: m.ClassTest) -> dict[str, Any]:
    """Carte du prof : réussite par compétence, erreurs types fréquentes, questions ratées par presque tous."""
    course = db.get(m.Course, t.course_id)
    pack = load_pack_cached(db, db.get(m.ChapterPack, t.pack_id))
    rows = list(db.scalars(select(m.ClassTestResult).where(m.ClassTestResult.test_id == t.id)))
    # Dernière tentative de chaque élève seulement.
    last: dict[uuid.UUID, str] = {}
    for r in sorted(rows, key=lambda r: r.answered_at or r.created_at):
        last[r.student_id] = r.attempt
    rows = [r for r in rows if last.get(r.student_id) == r.attempt]
    names = {u.id: u.display_name for u in students_of(db, course)}
    by_comp: dict[str, dict[uuid.UUID, list[float]]] = {}
    for r in rows:
        if r.fraction is not None:
            by_comp.setdefault(r.competency, {}).setdefault(r.student_id, []).append(r.fraction)
    comps = []
    for code in t.competencies:
        per = by_comp.get(code, {})
        ok = [sid for sid, fs in per.items() if sum(fs) / len(fs) >= RIGHT]
        weak = [sid for sid, fs in per.items() if sum(fs) / len(fs) < WRONG]
        c = pack.competencies.get(code)
        comps.append({"code": code, "label": c.label if c else code, "students": len(per), "succeeded": len(ok),
                      "struggling": sorted(names.get(s, "Élève") for s in weak)})
    mis: dict[str, set[uuid.UUID]] = {}
    for r in rows:
        if r.misconception:
            mis.setdefault(r.misconception, set()).add(r.student_id)
    errors = [{"code": code, "label": pack.misconceptions[code].label if code in pack.misconceptions else code,
               "students": sorted(names.get(s, "Élève") for s in sids)}
              for code, sids in sorted(mis.items(), key=lambda kv: -len(kv[1]))]
    questions = []
    for q in t.questions:
        fs = [r.fraction for r in rows if r.question == q["id"] and r.fraction is not None]
        rate = sum(1 for f in fs if f >= RIGHT) / len(fs) if fs else None
        questions.append({"id": q["id"], "statement": q["statement"], "competency": q["competency"],
                          "answered": len(fs), "success_rate": rate,
                          "alert": rate is not None and len(fs) >= 3 and rate < 0.3})
    return {"test": out(t), "students": len({r.student_id for r in rows}), "competencies": comps,
            "misconceptions": errors, "questions": questions}
