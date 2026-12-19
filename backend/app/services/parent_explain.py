"""IA explicative pour les parents (espace Vie de classe) : « Comprendre ».

Le parent choisit une question (les notes, une note précise, les compétences, le tuteur, aider à la maison) ou écrit
la sienne. La réponse s'appuie UNIQUEMENT sur les données de son enfant, dans la langue de l'interface du parent.

Deux étages :
1. Le guide : une réponse construite ici, sans IA, à partir des données (notes, révisions, compétences). Elle sert
   toujours de base, et seule quand l'IA est hors ligne, indisponible ou interdite par le profil légal du pays.
2. L'IA (prompt `explain_for_parent`) : reformule ou répond à une question libre à partir des mêmes faits, avec des
   règles strictes (aucun avis sur un professeur, aucun diagnostic, renvoi vers l'établissement pour le sensible).

Une question sensible (santé, harcèlement, conflit...) ne part jamais à l'IA : elle reçoit directement l'invitation
à contacter l'établissement. Rien n'est conservé de la conversation ; l'appel à l'IA est journalisé comme les autres
(`llm_call` : empreinte de l'entrée, réponse)."""
from __future__ import annotations

import re
import unicodedata
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app import models as m
from app.i18n.messages import tr, ui_locale

TOPICS = ("overview", "grade", "competencies", "tutor", "home", "question")
LANGUAGE_NAME = {"fr": "français", "en": "anglais", "ar": "arabe standard moderne, simple"}
MAX_QUESTION = 500

# Mots qui signalent une question à traiter avec l'établissement, pas par l'IA (minuscules, sans accents).
SENSITIVE = (
    "harcel", "insult", "menace", "violence", "frappe", "bagarre", "racket", "malade", "maladie", "sante", "medecin",
    "medicament", "triste", "depress", "suicid", "angoiss", "anxi", "peur", "pleure", "injuste", "injustice",
    "punition", "puni", "sanction", "exclu", "renvoi", "discrimin", "racis", "handicap", "dyslex", "tdah",
    "bully", "harass", "threat", "sick", "illness", "doctor", "sad", "anxious", "afraid", "unfair", "punish",
    "تحرش", "تنمر", "عنف", "ضرب", "مريض", "مرض", "حزين", "اكتئاب", "انتحار", "خوف", "ظلم", "عقوبة", "طرد",
)
KEYWORDS = {  # question libre, sans IA : sujet le plus proche
    "competencies": ("competence", "acquis", "consolider", "maitris", "skill", "competenc", "كفاء", "مهار"),
    "tutor": ("tuteur", "neorys", "indice", "exercice", "revision", "tutor", "hint", "exercise",
              "مرافق", "تمرين", "مراجع"),
    "home": ("aider", "maison", "devoirs", "help", "home", "مساعد", "البيت", "المنزل"),
    "overview": ("note", "moyenne", "releve", "controle", "mark", "grade", "test", "نقط", "نقطة", "فرض"),
}


class ExplainError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _has(q: str, word: str) -> bool:
    """Mot latin : au début d'un mot (« sante » ne doit pas trouver « intéressante ») ; arabe : n'importe où."""
    return word in q if not word.isascii() else re.search(rf"\b{re.escape(word)}", q) is not None


def is_sensitive(question: str) -> bool:
    q = _fold(question)
    return any(_has(q, w) for w in SENSITIVE)


def _num(x: float) -> str:
    return f"{x:g}".replace(".", "," if ui_locale() == "fr" else ".")


def _first_name(student: m.User) -> str:
    """Le prénom suffit (« Inès (élève A) » → « Inès ») : rien d'autre ne part à l'IA."""
    name = re.sub(r"\(.*?\)", "", student.pseudonym or student.display_name).strip()
    return name.split()[0] if name else student.display_name


# --------------------------------------------------------------------------- les faits
def _facts(db: Session, student: m.User) -> dict[str, Any]:
    from app.services import releve
    from app.services.student_view import student_courses, student_progress

    rep = releve.report(db, student, for_parent=True)
    states = {"mastered": 0, "in_progress": 0, "fragile": 0, "not_observed": 0}
    fragile: list[str] = []
    for ch in student_progress(db, student, student_courses(db, student), published_only=True):
        for c in ch.get("competencies", []):
            states[c["state"]] = states.get(c["state"], 0) + 1
            if c["state"] == "fragile":
                fragile.append(c["label"])
    return {"report": rep, "states": states, "fragile": fragile}


def _grades(rep: dict[str, Any]):
    for s in rep["subjects"]:
        for g in s["grades"]:
            yield s, g


def _revision_items(rep: dict[str, Any]) -> list[str]:
    out = []
    for s, g in _grades(rep):
        if g["score"] is None or not g["below"] or not s["neorys"]:
            continue
        if g["done"]:
            out.append(tr("explain.revisionDone", name=g["name"]))
        elif g.get("progress") and g["progress"]["total"]:
            out.append(tr("explain.revisionStep", name=g["name"], done=g["progress"]["done"],
                          total=g["progress"]["total"]))
    return out


def guide_overview(child: str, f: dict[str, Any]) -> str:
    rep = f["report"]
    graded = [(s, g) for s, g in _grades(rep) if g["score"] is not None]
    if not graded:
        return tr("explain.noData", child=child)
    mx, pm = _num(rep["max"]), _num(rep["pass_mark"])
    lines = [tr("explain.overview.count", child=child, count=len(graded),
                subjects=len({s["code"] for s, _ in graded}))]
    below = [f"{s['label']} {_num(g['score'])} ({g['name']})" for s, g in graded if g["below"]]
    lines.append(tr("explain.overview.below", pm=pm, max=mx, list="; ".join(below))
                 if below else tr("explain.overview.noneBelow", pm=pm, max=mx))
    rev = _revision_items(rep)
    if rev:
        lines.append(tr("explain.overview.revision", list="; ".join(rev)))
    lines.append(tr("explain.overview.end"))
    return "\n".join(lines)


def guide_grade(db: Session, student: m.User, child: str, f: dict[str, Any], grade_id: str | None) -> str:
    from app.services import moodle

    rep = f["report"]
    found = next(((s, g) for s, g in _grades(rep) if g["id"] and g["id"] == grade_id), None)
    if found is None:
        raise ExplainError("Note inconnue.", 404)
    s, g = found
    mx, pm = _num(rep["max"]), _num(rep["pass_mark"])
    lines = [tr("explain.grade.head", name=g["name"], subject=s["label"], child=child, score=_num(g["score"]),
                max=mx)]
    lines.append(tr("explain.grade.below" if g["below"] else "explain.grade.above", pm=pm, max=mx))
    if s["neorys"]:
        try:
            parts = moodle.plan(db, student, g["id"], touch=False)["parts"]
        except Exception:  # noqa: BLE001  (contrôle sans compétence reconnue : pas de détail)
            parts = []
        if parts:
            lines.append(tr("explain.grade.comps", list="; ".join(p["label"] for p in parts)))
        if g["below"]:
            if g["done"]:
                lines.append(tr("explain.grade.revisionDone", child=child))
            elif g.get("progress") and g["progress"]["total"]:
                lines.append(tr("explain.grade.revision", done=g["progress"]["done"], total=g["progress"]["total"]))
    elif g["below"]:
        lines.append(tr("explain.grade.noNeorys"))
    return "\n".join(lines)


def guide_competencies(child: str, f: dict[str, Any]) -> str:
    st = f["states"]
    lines = [tr("explain.comp.intro")]
    lines += [f"- {tr(f'explain.state.{k}')}" for k in ("not_observed", "fragile", "in_progress", "mastered")]
    if sum(st.values()) == 0 or st["not_observed"] == sum(st.values()):
        lines.append(tr("explain.comp.none", child=child))
    else:
        lines.append(tr("explain.comp.child", child=child, mastered=st["mastered"], progress=st["in_progress"],
                        fragile=st["fragile"], unseen=st["not_observed"]))
        if f["fragile"]:
            lines.append(tr("explain.comp.fragile", list="; ".join(f["fragile"][:6])))
    lines.append(tr("explain.comp.end"))
    return "\n".join(lines)


def guide_tutor(child: str, f: dict[str, Any]) -> str:
    lines = [tr("explain.about"), tr("explain.tutor.modes", child=child), tr("explain.tutor.end", child=child)]
    rev = _revision_items(f["report"])
    if rev:
        lines.append(tr("explain.overview.revision", list="; ".join(rev)))
    return "\n".join(lines)


def guide_home(child: str) -> str:
    return "\n".join(f"- {tr(f'explain.home.{i}', child=child)}" for i in range(1, 6))


def _topic_of(question: str) -> str | None:
    q = _fold(question)
    for topic, words in KEYWORDS.items():
        if any(_has(q, w) for w in words):
            return topic
    return None


# --------------------------------------------------------------------------- réponse
def _provider_allowed(db: Session, student: m.User):
    """Le fournisseur d'IA configuré, ou None si le profil légal du pays interdit une IA distante."""
    from app.config import get_settings
    from app.llm.provider import get_provider
    from app.services import exams as xs

    provider = get_provider(get_settings().llm_provider)
    if provider.name == "offline":
        return None
    try:
        pack = xs.pack_of(xs.pack_code_of(db, student))
        if xs.is_remote(provider) and not pack.legal.foreign_ai_api:
            return None
    except Exception:  # noqa: BLE001  (pack pays introuvable : on reste prudent, pas d'IA distante)
        if xs.is_remote(provider):
            return None
    return provider


def explain(db: Session, parent: m.User, student_id: uuid.UUID, topic: str, *, question: str | None = None,
            grade_id: str | None = None) -> dict[str, Any]:
    from app.llm.provider import LlmOutputInvalid, LlmService, LlmUnavailable
    from app.services import guardians as gd

    if topic not in TOPICS:
        raise ExplainError("Question inconnue.")
    g, student = gd.link_for(db, parent, student_id)
    if g.consent_at is None or not g.receives_grades:
        raise ExplainError(tr("explain.unavailable"), 403)
    question = (question or "").strip()[:MAX_QUESTION]
    if topic == "question" and not question:
        raise ExplainError("Écrivez votre question.")
    child = _first_name(student)

    if topic == "question" and is_sensitive(question):
        return {"answer": tr("explain.sensitive"), "contact_teacher": True, "source": "guide"}

    f = _facts(db, student)
    overview = guide_overview(child, f)
    if topic == "overview":
        guide = overview
    elif topic == "grade":
        guide = guide_grade(db, student, child, f, grade_id)
    elif topic == "competencies":
        guide = guide_competencies(child, f)
    elif topic == "tutor":
        guide = guide_tutor(child, f)
    elif topic == "home":
        guide = guide_home(child)
    else:
        near = _topic_of(question)
        guide = {"competencies": lambda: guide_competencies(child, f), "tutor": lambda: guide_tutor(child, f),
                 "home": lambda: guide_home(child), "overview": lambda: overview}.get(near, lambda: None)()
        if guide is None:
            guide = tr("explain.unknown", child=child)

    provider = _provider_allowed(db, student)
    # Les questions toutes faites ont une réponse exacte et vérifiable : l'IA n'est utile que pour une question libre.
    if provider is None or topic != "question":
        return {"answer": guide, "contact_teacher": False, "source": "guide"}

    facts = "\n\n".join(x for x in (overview, guide_competencies(child, f)) if x)
    svc = LlmService(provider, db)
    try:
        out, _call = svc.run("explain_for_parent", {
            "language": LANGUAGE_NAME.get(ui_locale(), "français"), "child": child, "facts": facts,
            "about": tr("explain.about"), "question": question, "_lang": "fr", "_guide": guide})
    except (LlmUnavailable, LlmOutputInvalid):
        return {"answer": guide, "contact_teacher": False, "source": "guide"}
    return {"answer": out.answer.strip(), "contact_teacher": out.contact_teacher, "source": "ai"}


def questions(db: Session, parent: m.User, student_id: uuid.UUID) -> dict[str, Any]:
    """Ce que le parent peut demander : les questions toutes faites et les notes qu'on peut expliquer une à une."""
    from app.services import guardians as gd
    from app.services import releve

    g, student = gd.link_for(db, parent, student_id)
    if g.consent_at is None or not g.receives_grades:
        raise ExplainError(tr("explain.unavailable"), 403)
    rep = releve.report(db, student, for_parent=True)
    grades = [{"id": gr["id"], "name": gr["name"], "subject": s["label"], "score": gr["score"], "below": gr["below"]}
              for s, gr in _grades(rep) if gr["id"]]
    grades.sort(key=lambda x: (not x["below"], x["subject"]))
    return {"child": _first_name(student), "grades": grades, "max": rep["max"]}
