"""« Préparer le Brevet / le Bac » : bibliothèque d'annales par pays (lot S10, docs/20-annales.md).

Chaîne : sujet officiel (fichier ou lien d'une source du pack pays) → lecture sans IA → corrigé, méthodes,
indices et erreurs fréquentes rédigés par un LLM distant → relecture et validation par un enseignant →
publication pour tous les élèves du niveau d'examen du pays, et indexation dans le RAG local.

Le LLM ne corrige jamais : une réponse finale (`value`, `expression`) est comparée par SymPy à la réponse
validée ; une question ouverte est auto-évaluée par l'élève avec le barème validé.
"""
from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.ai.embeddings import Embedder, EmbeddingUnavailable, cosine
from app.country_packs.loader import GENERIC, CountryPackError, get_pack
from app.country_packs.schema import CountryPack, Exam, ExamSource
from app.llm.provider import LlmProvider, LlmService, LlmUnavailable
from app.models.exams import ATTEMPT_MODES
from app.services.documents import SUPPORTED, DocumentUnreadable, parse_document

PROMPT_ID = "exam_prepare"
MAX_FILE = 20 * 1024 * 1024
LOCAL_PROVIDERS = ("offline", "replay", "ollama")


class ExamError(ValueError):
    """Refus métier : le message est montré tel quel à l'enseignant ou à l'élève."""

    def __init__(self, code: str, message: str, status: int = 409):
        super().__init__(message)
        self.code, self.status = code, status


# --------------------------------------------------------------------------- pays et niveaux
def pack_code_of(db: Session, user: m.User) -> str:
    """Pack pays de l'établissement de l'utilisateur (générique sans établissement ni pack)."""
    inst = db.get(m.Institution, user.institution_id) if user.institution_id else None
    country = db.get(m.Country, inst.country) if inst else None
    return (country.pack_code if country and country.pack_code else GENERIC).lower()


def pack_of(code: str) -> CountryPack:
    try:
        return get_pack(code)
    except CountryPackError as exc:
        raise ExamError("exams.pack", str(exc), 404) from exc


def student_levels(db: Session, user: m.User) -> set[str]:
    rows = db.scalars(select(m.Group.level).join(m.GroupMember, m.GroupMember.group_id == m.Group.id)
                      .where(m.GroupMember.user_id == user.id))
    return {lv for lv in rows if lv}


def exams_for_student(db: Session, user: m.User) -> tuple[CountryPack, list[Exam]]:
    """Examens du pays dont le niveau est celui d'une classe de l'élève (3e → Brevet, Tle → Bac…)."""
    pack = pack_of(pack_code_of(db, user))
    levels = student_levels(db, user)
    return pack, [e for e in pack.exams.exams if e.level in levels]


def exam_of(pack: CountryPack, code: str) -> Exam:
    exam = next((e for e in pack.exams.exams if e.code == code), None)
    if exam is None:
        raise ExamError("exams.unknownExam", f"Examen inconnu dans le pack {pack.ref} : {code}", 422)
    return exam


def source_of(pack: CountryPack, code: str) -> ExamSource:
    src = next((s for s in pack.exams.sources if s.code == code), None)
    if src is None:
        raise ExamError("exams.unknownSource", f"Source inconnue dans le pack {pack.ref} : {code}", 422)
    return src


def subject_label(pack: CountryPack, code: str) -> str:
    return next((s.label for s in pack.subjects.catalog if s.code == code), code)


def catalog(pack: CountryPack) -> dict[str, Any]:
    return {
        "pack": pack.ref,
        "exams": [{"code": e.code, "label": e.label, "level": e.level,
                   "subjects": [{"code": s.subject, "label": subject_label(pack, s.subject),
                                 "duration_min": s.duration_min, "points": s.points} for s in e.subjects]}
                  for e in pack.exams.exams],
        "sources": [s.model_dump() for s in pack.exams.sources],
        "remote_ai_allowed": pack.legal.foreign_ai_api,
    }


# --------------------------------------------------------------------------- import
def check_url(src: ExamSource, url: str) -> str:
    """Seuls les domaines déclarés par la source du pack sont acceptés (pas de collecte libre sur le Web)."""
    u = urlparse(url.strip())
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not any(host == d or host.endswith("." + d) for d in src.domains):
        raise ExamError("exams.domain", f"Lien refusé : seuls les sites de « {src.label} » sont acceptés "
                                        f"({', '.join(src.domains)}).", 422)
    return u.geturl()


def fetch(src: ExamSource, url: str) -> tuple[str, bytes]:
    """Télécharge un sujet sur le site officiel de la source (PDF, DOCX)."""
    import httpx

    url = check_url(src, url)
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=60) as r:
            r.raise_for_status()
            final = urlparse(str(r.url)).hostname or ""
            if not any(final == d or final.endswith("." + d) for d in src.domains):
                raise ExamError("exams.domain", "Le lien redirige hors du site officiel : refusé.", 422)
            data = b""
            for part in r.iter_bytes():
                data += part
                if len(data) > MAX_FILE:
                    raise ExamError("exams.tooBig", "Fichier trop volumineux (20 Mo au plus).", 413)
    except httpx.HTTPError as exc:
        raise ExamError("exams.fetch", f"Téléchargement impossible : {exc}", 502) from exc
    name = urlparse(url).path.rsplit("/", 1)[-1] or "sujet.pdf"
    ctype = r.headers.get("content-type", "")
    if "." not in name:
        name += ".pdf" if "pdf" in ctype else ".docx"
    return name, data


def import_paper(db: Session, user: m.User, pack: CountryPack, *, exam: str, subject: str, year: int,
                 source: str, filename: str, data: bytes, session: str | None = None,
                 source_url: str | None = None, locale: str | None = None) -> m.ExamPaper:
    ex = exam_of(pack, exam)
    sub = next((s for s in ex.subjects if s.subject == subject), None)
    if sub is None:
        raise ExamError("exams.unknownSubject", f"Matière absente de l'examen {ex.label} : {subject}", 422)
    src = source_of(pack, source)
    if ex.code not in src.exams:
        raise ExamError("exams.sourceExam", f"La source « {src.label} » ne publie pas de sujets de {ex.label}.", 422)
    if src.reuse == "forbidden":
        raise ExamError("exams.sourceForbidden", f"La source « {src.label} » ne peut pas alimenter la bibliothèque.",
                        422)
    if source_url:
        source_url = check_url(src, source_url)
    if len(data) > MAX_FILE:
        raise ExamError("exams.tooBig", "Fichier trop volumineux (20 Mo au plus).", 413)
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in SUPPORTED:
        raise ExamError("exams.format", "Format non pris en charge (PDF, DOCX, PPTX, MD).", 422)
    sha = hashlib.sha256(data).hexdigest()
    code = pack.manifest.code
    if db.scalar(select(m.ExamPaper.id).where(m.ExamPaper.country_pack == code, m.ExamPaper.sha256 == sha)):
        raise ExamError("exams.duplicate", "Ce sujet est déjà dans la bibliothèque.")
    try:
        chunks = parse_document(data, ext)
    except DocumentUnreadable as exc:
        raise ExamError("exams.unreadable", str(exc), 422) from exc
    title = f"{ex.label} {year} — {subject_label(pack, subject)}" + (f" ({session})" if session else "")
    paper = m.ExamPaper(
        country_pack=code, exam=ex.code, subject=subject, year=year, session=session, title=title,
        locale=(locale or pack.manifest.locales[0])[:8], duration_min=sub.duration_min, points=sub.points,
        source_code=src.code, source_url=source_url, licence=src.licence,
        licence_checked_by=user.id if src.reuse == "allowed" else None,
        filename=filename, mime_type=SUPPORTED[ext], sha256=sha, content=data,
        blocks=[{"id": c.anchor, "kind": c.kind, "text": c.text} for c in chunks], created_by=user.id)
    db.add(paper)
    db.flush()
    return paper


# --------------------------------------------------------------------------- préparation par le LLM
def is_remote(provider: LlmProvider) -> bool:
    if provider.name in LOCAL_PROVIDERS:
        return False
    if provider.name == "openai_compat":
        inner = getattr(provider, "inner", provider)
        host = urlparse(getattr(inner, "base_url", "") or "").hostname or ""
        return host not in ("localhost", "127.0.0.1", "::1") and not host.endswith(".local")
    return True


def check_ai_allowed(pack: CountryPack, provider: LlmProvider) -> None:
    """Le profil légal du pays peut interdire l'envoi des données à une IA hébergée à l'étranger (20.4)."""
    if is_remote(provider) and not pack.legal.foreign_ai_api:
        raise ExamError("exams.aiForbidden", "Le profil légal du pays interdit une IA distante : configurez un "
                                             "modèle local pour préparer les annales.", 403)


def render_blocks(paper: m.ExamPaper) -> str:
    return "\n".join(f"[{b['id']}] {b['text']}" for b in paper.blocks)


def prepare(db: Session, paper: m.ExamPaper, svc: LlmService, embedder: Embedder | None = None) -> int:
    """Fait rédiger l'accompagnement ; remplace les questions non publiées. Renvoie le nombre de questions."""
    pack = pack_of(paper.country_pack)
    check_ai_allowed(pack, svc.provider)
    ex = exam_of(pack, paper.exam)
    variables = {"exam": ex.label, "subject": subject_label(pack, paper.subject), "level": ex.level,
                 "title": paper.title, "chunks": render_blocks(paper), "_replay_key": paper.sha256,
                 "_lang": paper.locale}
    out, call = svc.run(PROMPT_ID, variables)
    for q in list(db.scalars(select(m.ExamQuestion).where(m.ExamQuestion.paper_id == paper.id))):
        db.delete(q)
    db.flush()
    known = {b["id"] for b in paper.blocks}
    seen: set[str] = set()
    for i, d in enumerate(out.questions):
        number = d.number.strip()
        while number in seen:
            number += "'"
        seen.add(number)
        kind = d.answer_kind if d.expected and d.answer_kind != "open" and readable(d.expected) else "open"
        db.add(m.ExamQuestion(
            paper_id=paper.id, position=i, number=number, exercise=d.exercise or None, statement=d.statement,
            points=d.points, answer_kind=kind, expected=d.expected if kind != "open" else None,
            prep={"method": d.method, "hints": d.hints, "solution": d.solution,
                  "mistakes": [x.model_dump() for x in d.mistakes], "tips": d.tips, "skills": d.skills,
                  "criteria": d.criteria, "source_blocks": [b for b in d.source_blocks if b in known]}))
    paper.status, paper.error_message = "review", None
    paper.llm_call_id = call.id if call is not None else None
    db.flush()
    if embedder is not None:
        index_paper(db, paper, embedder)
    return len(out.questions)


def run_prepare(db: Session, paper: m.ExamPaper, svc: LlmService, embedder: Embedder | None = None) -> None:
    """Préparation avec repli : un échec laisse le sujet en `failed` avec son message, jamais bloqué."""
    try:
        prepare(db, paper, svc, embedder)
    except ExamError as exc:
        paper.status, paper.error_message = "failed", str(exc)
    except (LlmUnavailable, Exception) as exc:  # noqa: BLE001  le sujet ne reste jamais « en préparation »
        paper.status, paper.error_message = "failed", f"Préparation impossible : {exc}"
    db.flush()


# --------------------------------------------------------------------------- relecture et publication
EDITABLE = ("number", "exercise", "statement", "points", "answer_kind", "expected")


def figure_views(spec: dict[str, Any] | None) -> dict[str, Any] | None:
    """Figure du sujet : `given` (ce que voit l'élève avec l'énoncé) et `solution` (construction pas à pas,
    seulement s'il y en a une). None si la figure est absente ou invalide."""
    if not spec:
        return None
    from app.figures.check import replay
    from app.figures.schema import FigureSpec

    try:
        full = replay(FigureSpec.model_validate(spec))
    except Exception:  # noqa: BLE001
        return None
    return {"given": dict(full, steps=[]), "solution": full if full["steps"] else None}


def check_figure(spec: dict[str, Any] | None) -> dict[str, Any] | None:
    if spec in (None, {}):
        return None
    if figure_views(spec) is None:
        raise ExamError("exams.figure", "Figure illisible : vérifie les objets et leurs coordonnées.", 422)
    return spec
PREP_KEYS = ("method", "hints", "solution", "mistakes", "tips", "skills", "criteria")


def update_question(q: m.ExamQuestion, data: dict[str, Any]) -> None:
    for k in EDITABLE:
        if k in data:
            setattr(q, k, data[k])
    if q.answer_kind != "open" and not (q.expected and readable(q.expected)):
        raise ExamError("exams.expected", "Réponse attendue illisible : écris un nombre ou une expression.", 422)
    if q.answer_kind == "open":
        q.expected = None
    prep = dict(q.prep or {})
    for k in PREP_KEYS:
        if k in data:
            prep[k] = data[k]
    if "figure" in data:
        prep["figure"] = check_figure(data["figure"])
    q.prep = prep
    q.validated_by, q.validated_at = None, None  # toute modification se relit


def validate_question(q: m.ExamQuestion, user: m.User) -> None:
    if not (q.prep or {}).get("solution"):
        raise ExamError("exams.noSolution", "Une question sans corrigé ne peut pas être validée.", 422)
    q.validated_by, q.validated_at = user.id, datetime.now(UTC)


def questions_of(db: Session, paper: m.ExamPaper) -> list[m.ExamQuestion]:
    return list(db.scalars(select(m.ExamQuestion).where(m.ExamQuestion.paper_id == paper.id)
                           .order_by(m.ExamQuestion.position)))


def publish(db: Session, paper: m.ExamPaper, user: m.User, embedder: Embedder | None = None) -> None:
    qs = questions_of(db, paper)
    if paper.status not in ("review", "archived") or not qs:
        raise ExamError("exams.notReady", "Le sujet n'a pas encore été préparé.")
    if paper.licence_checked_by is None:
        raise ExamError("exams.licence", "Vérifie d'abord que la licence du sujet permet sa réutilisation.")
    pending = [q.number for q in qs if q.validated_by is None]
    if pending:
        raise ExamError("exams.pending", f"Questions encore à valider : {', '.join(pending)}.")
    paper.status, paper.published_by, paper.published_at = "published", user.id, datetime.now(UTC)
    if embedder is not None:
        index_paper(db, paper, embedder)
    db.flush()


# --------------------------------------------------------------------------- RAG local
def question_text(q: m.ExamQuestion) -> str:
    return " ".join(x for x in (q.exercise or "", q.statement, (q.prep or {}).get("method", "")) if x)


def index_paper(db: Session, paper: m.ExamPaper, embedder: Embedder) -> None:
    qs = questions_of(db, paper)
    try:
        vectors = embedder.embed([question_text(q) for q in qs]) if qs else []
    except EmbeddingUnavailable:
        return
    for q, v in zip(qs, vectors, strict=True):
        q.embedding, q.embedding_model = v, embedder.model_id


def similar(db: Session, q: m.ExamQuestion, embedder: Embedder, k: int = 3) -> list[dict[str, Any]]:
    """Questions semblables des AUTRES annales publiées du même examen et de la même matière."""
    paper = db.get(m.ExamPaper, q.paper_id)
    try:
        ref = embedder.embed([question_text(q)])[0]
    except EmbeddingUnavailable:
        return []
    rows = db.execute(select(m.ExamQuestion, m.ExamPaper).join(m.ExamPaper)
                      .where(m.ExamPaper.status == "published", m.ExamPaper.id != paper.id,
                             m.ExamPaper.country_pack == paper.country_pack, m.ExamPaper.exam == paper.exam,
                             m.ExamPaper.subject == paper.subject,
                             m.ExamQuestion.embedding_model == embedder.model_id)).all()
    scored = sorted(((cosine(ref, list(o.embedding)), o, p) for o, p in rows), key=lambda t: -t[0])
    return [{"paper": str(p.id), "paper_title": p.title, "question": str(o.id), "number": o.number,
             "statement": o.statement, "method": (o.prep or {}).get("method", ""), "score": round(s, 3)}
            for s, o, p in scored[:k] if s > 0.2]


# --------------------------------------------------------------------------- vérification d'une réponse
_UNIT = re.compile(r"\s*(?:[a-zA-Zµ°%€$²³]+\s*)+$")


def _expr(text: str):
    from app.domain_engines.algebra_linear.engine import parse

    t = str(text).strip().rstrip(".")
    t = t.split("=")[-1] if "=" in t else t
    return parse(_UNIT.sub("", t) or t)


def readable(text: str) -> bool:
    try:
        _expr(text)
        return True
    except Exception:  # noqa: BLE001
        return False


def same_answer(given: str, expected: str) -> bool | None:
    """Vrai si égales (SymPy), à 0,1 % près pour un nombre décimal ; None si la réponse est illisible."""
    import sympy as sp

    try:
        a, b = _expr(given), _expr(expected)
    except Exception:  # noqa: BLE001
        return None
    try:
        if sp.simplify(a - b) == 0:
            return True
        if a.is_number and b.is_number:
            fb = float(b)
            return abs(float(a) - fb) <= max(1e-9, abs(fb) * 1e-3)
    except Exception:  # noqa: BLE001
        return False
    return False


@dataclass
class Check:
    result: str  # correct | incorrect | unreadable | open
    feedback: str | None = None


def check(q: m.ExamQuestion, answer: str) -> Check:
    if q.answer_kind == "open" or not q.expected:
        return Check("open")
    ok = same_answer(answer, q.expected)
    if ok is None:
        return Check("unreadable")
    if ok:
        return Check("correct")
    for mk in (q.prep or {}).get("mistakes", []):
        if mk.get("answer") and same_answer(answer, mk["answer"]):
            return Check("incorrect", mk.get("feedback"))
    return Check("incorrect")


# --------------------------------------------------------------------------- travail de l'élève
def visible_paper(db: Session, user: m.User, paper_id: str) -> m.ExamPaper:
    pack, exams = exams_for_student(db, user)
    try:
        paper = db.get(m.ExamPaper, uuid.UUID(str(paper_id)))
    except ValueError:
        paper = None
    if (paper is None or paper.status != "published" or paper.country_pack != pack.manifest.code
            or paper.exam not in {e.code for e in exams}):
        raise ExamError("exams.notFound", "Sujet introuvable.", 404)
    return paper


def library(db: Session, user: m.User) -> dict[str, Any]:
    pack, exams = exams_for_student(db, user)
    papers = list(db.scalars(select(m.ExamPaper).where(
        m.ExamPaper.status == "published", m.ExamPaper.country_pack == pack.manifest.code,
        m.ExamPaper.exam.in_([e.code for e in exams]))
        .order_by(m.ExamPaper.year.desc(), m.ExamPaper.title))) if exams else []
    attempts = list(db.scalars(select(m.ExamAttempt).where(m.ExamAttempt.student_id == user.id)
                               .order_by(m.ExamAttempt.created_at.desc())))
    last: dict[uuid.UUID, m.ExamAttempt] = {}
    for a in attempts:
        last.setdefault(a.paper_id, a)
    return {"exams": [{"code": e.code, "label": e.label, "level": e.level,
                       "subjects": [{"code": s.subject, "label": subject_label(pack, s.subject)} for s in e.subjects]}
                      for e in exams],
            "papers": [dict(paper_summary(pack, p), last=attempt_summary(last[p.id]) if p.id in last else None)
                       for p in papers]}


def paper_summary(pack: CountryPack, p: m.ExamPaper) -> dict[str, Any]:
    return {"id": str(p.id), "title": p.title, "exam": p.exam, "subject": p.subject,
            "subject_label": subject_label(pack, p.subject), "year": p.year, "session": p.session,
            "duration_min": p.duration_min, "points": p.points, "status": p.status, "locale": p.locale}


def attempt_summary(a: m.ExamAttempt) -> dict[str, Any]:
    return {"id": str(a.id), "mode": a.mode, "submitted": a.submitted_at is not None, "score": a.score,
            "deadline": a.deadline.isoformat() if a.deadline else None}


def start(db: Session, paper: m.ExamPaper, student: m.User, mode: str) -> m.ExamAttempt:
    if mode not in ATTEMPT_MODES:
        raise ExamError("exams.mode", f"Mode inconnu : {mode}", 422)
    if mode == "practice":
        open_ = db.scalar(select(m.ExamAttempt).where(m.ExamAttempt.paper_id == paper.id,
                                                      m.ExamAttempt.student_id == student.id,
                                                      m.ExamAttempt.mode == "practice"))
        if open_ is not None:
            return open_
    a = m.ExamAttempt(paper_id=paper.id, student_id=student.id, mode=mode, answers={},
                      deadline=datetime.now(UTC) + timedelta(minutes=paper.duration_min) if mode == "mock" else None)
    db.add(a)
    db.flush()
    return a


def attempt_of(db: Session, student: m.User, attempt_id: str) -> m.ExamAttempt:
    try:
        a = db.get(m.ExamAttempt, uuid.UUID(str(attempt_id)))
    except ValueError:
        a = None
    if a is None or a.student_id != student.id:
        raise ExamError("exams.notFound", "Travail introuvable.", 404)
    return a


def question_of(db: Session, a: m.ExamAttempt, question_id: str) -> m.ExamQuestion:
    try:
        q = db.get(m.ExamQuestion, uuid.UUID(str(question_id)))
    except ValueError:
        q = None
    if q is None or q.paper_id != a.paper_id:
        raise ExamError("exams.notFound", "Question introuvable.", 404)
    return q


def expired(a: m.ExamAttempt) -> bool:
    return a.mode == "mock" and a.deadline is not None and datetime.now(UTC) > a.deadline + timedelta(seconds=30)


def _set(a: m.ExamAttempt, q: m.ExamQuestion, **values) -> dict[str, Any]:
    answers = dict(a.answers or {})
    entry = dict(answers.get(str(q.id)) or {})
    entry.update(values)
    answers[str(q.id)] = entry
    a.answers = answers  # nouvelle valeur : SQLAlchemy voit le changement du JSONB
    return entry


def answer(a: m.ExamAttempt, q: m.ExamQuestion, text: str) -> dict[str, Any]:
    if a.submitted_at is not None:
        raise ExamError("exams.submitted", "Copie déjà rendue.")
    if expired(a):
        raise ExamError("exams.expired", "Le temps de l'examen blanc est écoulé : rends ta copie.")
    c = check(q, text)
    entry = _set(a, q, answer=text[:4000], result=c.result, feedback=c.feedback,
                 tries=int(((a.answers or {}).get(str(q.id)) or {}).get("tries", 0)) + 1)
    if a.mode == "mock":  # rien n'est dit pendant l'examen blanc
        return {"saved": True}
    return {"saved": True, "result": entry["result"], "feedback": entry["feedback"]}


def help_rungs(q: m.ExamQuestion) -> list[dict[str, Any]]:
    """Échelle d'aide : méthode, indices, puis corrigé pas à pas."""
    prep = q.prep or {}
    rungs = [{"kind": "method", "text": prep.get("method", "")}] if prep.get("method") else []
    rungs += [{"kind": "hint", "text": h} for h in prep.get("hints", [])]
    fig = figure_views(prep.get("figure"))
    rungs.append({"kind": "solution", "steps": prep.get("solution", []), "expected": q.expected,
                  "tips": prep.get("tips", []), "criteria": prep.get("criteria", []),
                  "figure": fig["solution"] if fig else None})
    return rungs


def help_next(a: m.ExamAttempt, q: m.ExamQuestion) -> dict[str, Any]:
    """Aide suivante. Le corrigé ne vient qu'après une réponse de l'élève, ou une fois tous les indices vus."""
    if a.mode == "mock" and a.submitted_at is None:
        raise ExamError("exams.mockHelp", "Pas d'aide pendant l'examen blanc : rends ta copie pour voir le corrigé.")
    rungs = help_rungs(q)
    entry = (a.answers or {}).get(str(q.id)) or {}
    level = int(entry.get("help", 0))
    if level >= len(rungs):
        return {"level": level, "total": len(rungs), "rung": rungs[-1], "done": True}
    rung = rungs[level]
    _set(a, q, help=level + 1)
    return {"level": level + 1, "total": len(rungs), "rung": rung, "done": level + 1 == len(rungs)}


def submit(a: m.ExamAttempt, qs: list[m.ExamQuestion]) -> None:
    if a.submitted_at is not None:
        return
    a.submitted_at = datetime.now(UTC)
    a.score = score(a, qs)


def score(a: m.ExamAttempt, qs: list[m.ExamQuestion]) -> float:
    total = 0.0
    for q in qs:
        e = (a.answers or {}).get(str(q.id)) or {}
        pts = q.points or 0.0
        if q.answer_kind != "open":
            total += pts if e.get("result") == "correct" else 0.0
        else:
            total += min(pts, max(0.0, float(e.get("self_points") or 0.0)))
    return round(total, 2)


def self_assess(a: m.ExamAttempt, q: m.ExamQuestion, points: float, qs: list[m.ExamQuestion]) -> None:
    if a.submitted_at is None:
        raise ExamError("exams.notSubmitted", "Rends d'abord ta copie, puis note-toi avec le barème.")
    if q.answer_kind != "open":
        raise ExamError("exams.autoChecked", "Cette question est corrigée automatiquement.", 422)
    _set(a, q, self_points=max(0.0, min(float(points), q.points or 0.0)))
    a.score = score(a, qs)


def on_scale(pack: CountryPack, paper: m.ExamPaper, value: float | None) -> float | None:
    """Note ramenée au barème du pays (ex. /20)."""
    if value is None or not paper.points:
        return None
    g = pack.grading
    if g.scale in ("points", "percent") and g.max:
        return round(value / paper.points * g.max, 1)
    return None


def check_llm() -> tuple[bool, str]:
    """Petit appel réel au fournisseur des annales (NEORYS_EXAM_LLM_PROVIDER, sinon LLM_PROVIDER)."""
    from app.config import get_settings
    from app.llm.provider import get_provider

    s = get_settings()
    name, model = (s.exam_llm_provider or s.llm_provider), (s.exam_llm_model or None)
    try:
        provider = get_provider(name, model=model)
        svc = LlmService(provider)
        svc.use_cache = False
        chunks = "[b001] 1. Calculer 2 + 3."
        out, _ = svc.run(PROMPT_ID, {"exam": "Test", "subject": "Mathématiques", "level": "3e", "title": "Test",
                                     "chunks": chunks, "_lang": "fr"})
    except Exception as exc:  # noqa: BLE001
        return False, f"ÉCHEC ({name}) : {exc}"
    q = out.questions[0]
    where = "distante" if is_remote(provider) else "locale"
    return True, (f"OK : fournisseur {name} ({where}, modèle {getattr(provider, 'model', '?')}) ; "
                  f"réponse attendue à « {q.statement} » : {q.expected}")


# --------------------------------------------------------------------------- hors connexion (S10, seconde partie)
def light_key(text: str) -> str | None:
    """Forme canonique d'une réponse rationnelle (« eq:19/12 »), lisible par le moteur léger du téléphone."""
    import sympy as sp

    try:
        v = _expr(text)
    except Exception:  # noqa: BLE001
        return None
    if v.is_Float:
        v = sp.Rational(str(v))
    return f"eq:{v.p}/{v.q}" if getattr(v, "is_Rational", False) else None


def light_check(q: m.ExamQuestion) -> dict[str, Any] | None:
    """Empreintes salées de la réponse attendue et des erreurs fréquentes : le téléphone vérifie un nombre sans
    connaître la réponse. None : vérification au retour du réseau (expression, valeur non rationnelle)."""
    from app.domain_engines.algebra_linear.engine import light_hash

    if q.answer_kind != "value" or not q.expected:
        return None
    key = light_key(q.expected)
    if key is None:
        return None
    salt = hashlib.sha256(f"exam|{q.id}".encode()).hexdigest()[:12]
    mistakes = []
    for mk in (q.prep or {}).get("mistakes", []):
        k = light_key(mk["answer"]) if mk.get("answer") else None
        if k and k != key:
            mistakes.append({"hash": light_hash(salt, k), "feedback": mk.get("feedback")})
    return {"salt": salt, "hash": light_hash(salt, key), "mistakes": mistakes}


def offline_bundle(db: Session, user: m.User) -> dict[str, Any]:
    """Annales publiées pour le niveau de l'élève, prêtes pour l'entraînement et l'examen blanc sans réseau."""
    pack, exams = exams_for_student(db, user)
    papers = list(db.scalars(select(m.ExamPaper).where(
        m.ExamPaper.status == "published", m.ExamPaper.country_pack == pack.manifest.code,
        m.ExamPaper.exam.in_([e.code for e in exams])).order_by(m.ExamPaper.year.desc(), m.ExamPaper.title))) \
        if exams else []
    out = []
    for p in papers:
        qs = []
        for q in questions_of(db, p):
            qs.append({"id": str(q.id), "number": q.number, "exercise": q.exercise, "statement": q.statement,
                       "points": q.points, "answer_kind": q.answer_kind, "skills": (q.prep or {}).get("skills", []),
                       "figure": (figure_views((q.prep or {}).get("figure")) or {}).get("given"),
                       "rungs": help_rungs(q), "check": light_check(q)})
        out.append(dict(paper_summary(pack, p), questions=qs, scale_max=pack.grading.max,
                        scale=pack.grading.scale))
    return {"format": 1, "generated_at": datetime.now(UTC).isoformat(), "pack": pack.ref,
            "exams": [{"code": e.code, "label": e.label, "level": e.level} for e in exams], "papers": out}


def sync_attempt(db: Session, user: m.User, body: dict[str, Any]) -> dict[str, Any]:
    """Travail fait sans réseau : créé avec l'identifiant du téléphone (renvoi sans doublon), puis complété.
    Les réponses sont toujours revérifiées ici ; une copie rendue sur le serveur ne change plus."""
    try:
        paper = visible_paper(db, user, body["paper"])
    except ExamError:
        return {"id": str(body["id"]), "status": "rejected"}
    a = db.get(m.ExamAttempt, body["id"])
    status = "updated"
    if a is None:
        a = m.ExamAttempt(id=body["id"], paper_id=paper.id, student_id=user.id, mode=body["mode"], answers={},
                          deadline=body.get("deadline"), note="offline")
        db.add(a)
        status = "created"
    elif a.student_id != user.id or a.paper_id != paper.id:
        return {"id": str(body["id"]), "status": "rejected"}
    qs = {str(q.id): q for q in questions_of(db, paper)}
    answers = dict(a.answers or {})
    for qid, w in (body.get("answers") or {}).items():
        q = qs.get(qid)
        if q is None:
            continue
        entry = dict(answers.get(qid) or {})
        if a.submitted_at is None and w.get("answer") is not None:
            c = check(q, str(w["answer"])[:4000])
            entry.update(answer=str(w["answer"])[:4000], result=c.result, feedback=c.feedback)
        entry["help"] = max(int(entry.get("help", 0)), int(w.get("help") or 0))
        if w.get("self_points") is not None and q.answer_kind == "open":
            entry["self_points"] = max(0.0, min(float(w["self_points"]), q.points or 0.0))
        answers[qid] = entry
    a.answers = answers
    just_submitted = False
    if body.get("submitted_at") and a.submitted_at is None:
        at = body["submitted_at"] if body["submitted_at"].tzinfo else body["submitted_at"].replace(tzinfo=UTC)
        a.submitted_at = min(at, datetime.now(UTC))
        just_submitted = True
    if a.submitted_at is not None:
        a.score = score(a, list(qs.values()))
    db.flush()
    if just_submitted:  # copie rendue hors connexion : même trace xAPI qu'en ligne
        from app.services import xapi

        xapi.record_exam(db, a)
    return {"id": str(a.id), "status": status, "score": a.score,
            "results": {k: {"result": v.get("result"), "feedback": v.get("feedback")} for k, v in answers.items()}}


# --------------------------------------------------------------------------- résultats pour l'enseignant
def class_results(db: Session, course: m.Course) -> dict[str, Any]:
    """Examens blancs rendus par les élèves de la classe : notes, et questions les moins réussies par sujet."""
    group = db.get(m.Group, course.group_id) if course.group_id else None
    inst = db.get(m.Institution, course.institution_id)
    country = db.get(m.Country, inst.country) if inst else None
    pack = pack_of((country.pack_code if country and country.pack_code else GENERIC).lower())
    exams = [e for e in pack.exams.exams if group is not None and e.level == group.level]
    if not exams:
        return {"exams": [], "students": [], "papers": []}
    members = list(db.execute(select(m.User.id, m.User.display_name).join(
        m.GroupMember, m.GroupMember.user_id == m.User.id).where(m.GroupMember.group_id == group.id)
        .order_by(m.User.display_name)))
    ids = [u for u, _ in members]
    rows = list(db.execute(select(m.ExamAttempt, m.ExamPaper).join(m.ExamPaper).where(
        m.ExamAttempt.student_id.in_(ids), m.ExamAttempt.mode == "mock", m.ExamAttempt.submitted_at.is_not(None),
        m.ExamPaper.subject == course.discipline).order_by(m.ExamAttempt.submitted_at.desc()))) if ids else []
    by_student: dict[uuid.UUID, list[dict[str, Any]]] = {}
    papers: dict[uuid.UUID, tuple[m.ExamPaper, list[m.ExamAttempt]]] = {}
    for a, p in rows:
        by_student.setdefault(a.student_id, []).append(
            {"paper": p.title, "score": a.score, "points": p.points, "on_scale": on_scale(pack, p, a.score),
             "at": a.submitted_at.isoformat()})
        papers.setdefault(p.id, (p, []))[1].append(a)
    out_papers = []
    for p, attempts in papers.values():
        latest: dict[uuid.UUID, m.ExamAttempt] = {}
        for a in attempts:  # dernier examen blanc de chaque élève sur ce sujet
            latest.setdefault(a.student_id, a)
        stats = []
        for q in questions_of(db, p):
            rates = []
            for a in latest.values():
                e = (a.answers or {}).get(str(q.id)) or {}
                if q.answer_kind != "open":
                    rates.append(1.0 if e.get("result") == "correct" else 0.0)
                elif e.get("self_points") is not None and q.points:
                    rates.append(float(e["self_points"]) / q.points)
            if rates:
                stats.append({"number": q.number, "statement": q.statement, "skills": (q.prep or {}).get("skills", []),
                              "success": round(sum(rates) / len(rates), 2), "n": len(rates)})
        scores = [a.score or 0.0 for a in latest.values()]
        out_papers.append({"id": str(p.id), "title": p.title, "students": len(latest), "points": p.points,
                           "average": round(sum(scores) / len(scores), 1) if scores else None,
                           "average_on_scale": on_scale(pack, p, sum(scores) / len(scores)) if scores else None,
                           "weakest": sorted(stats, key=lambda x: x["success"])[:3]})
    return {"exams": [{"code": e.code, "label": e.label} for e in exams], "scale_max": pack.grading.max,
            "students": [{"id": str(u), "name": n, "mocks": by_student.get(u, [])} for u, n in members],
            "papers": out_papers}
