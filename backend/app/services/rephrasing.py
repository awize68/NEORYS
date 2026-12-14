"""Reformulation des indices par le LLM, appuyée sur le cours validé : « préparer à froid, servir à chaud ».

  - À froid (`prepare_rephrasings`, commande `prepare-rephrasings`, la nuit) : pour chaque texte d'indice du pack
    (relance, relance après erreur, règle), le LLM propose une reformulation à partir des passages du cours
    trouvés par le RAG. Elle passe les garde-fous, puis attend la validation de l'enseignant (statut `proposed`).
  - À chaud (`rephrase_hint_request`) : l'élève clique « Je ne comprends pas ». Si une reformulation validée
    existe pour ce texte, elle est servie tout de suite, sans modèle. Sinon, et seulement si un vrai LLM est
    configuré, appel en direct avec les mêmes garde-fous.

Garde-fous (une sortie qui échoue n'est jamais montrée ; le texte du pack reste la référence) :
  1. aucun nombre absent de l'indice d'origine (pas de calcul, pas de solution) ;
  2. les passages cités figurent parmi ceux fournis ;
  3. la solution de l'exercice n'apparaît pas (contrôle par le moteur de domaine, à chaud) ;
  4. la reformulation n'est pas identique à l'original.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.ai.embeddings import Embedder
from app.ai.retrieval import Retriever
from app.core.hints import rephrasing_is_safe
from app.llm.provider import LlmOutputInvalid, LlmService, LlmUnavailable
from app.packs.schema import HintLadder, Pack

FIELDS = ("nudge", "nudge_error", "rule")
PROMPT_ID = "explain_with_sources"


def text_hash(text: str) -> str:
    return hashlib.sha256(text.strip().encode()).hexdigest()


def passages_block(sources: list[dict[str, Any]]) -> tuple[str, list[str]]:
    ids = [f"S{i + 1}" for i in range(len(sources))]
    lines = [f"[{sid}] § {s['title']} : {s['text']}" for sid, s in zip(ids, sources, strict=True)]
    return ("\n".join(lines) or "(aucun passage)"), ids


def _compact(text: str) -> str:
    return re.sub(r"\s", "", text.replace("−", "-")).lower()


def _solution_form(solution: str) -> str:
    """« 5 » → « x=5 » (un nombre seul est déjà couvert par le garde-fou 1) ; « x > -3 » tel quel."""
    sol = _compact(solution)
    return f"x={sol}" if re.fullmatch(r"-?\d+(?:[.,/]\d+)?", sol) else sol


def guard(original: str, text: str, cited: list[str], given: list[str],
          expected_solution: str | None = None) -> str | None:
    """Raison du refus, ou None si la reformulation peut être montrée."""
    if _compact(text) == _compact(original):
        return "identique au texte d'origine"
    if not rephrasing_is_safe(original, text):
        return "ajoute un nombre absent de l'indice"
    if any(c not in given for c in cited):
        return "cite un passage qui ne lui a pas été fourni"
    if expected_solution and _solution_form(expected_solution) in _compact(text):
        return "contient la solution de l'exercice"
    return None


def _sources_for_ladder(retriever: Retriever | None, h: HintLadder) -> list[dict[str, Any]]:
    if retriever is None:
        return []
    if h.misconception:
        found = retriever.for_object("misconception", h.misconception, k=2)
    elif h.competency:
        found = retriever.for_object("competency", h.competency, k=2)
    else:
        return []
    # à froid, pas d'exercice précis : le garde-fou « aucun nombre nouveau » empêche de recopier un exemple
    return [p.as_dict() for p in found]


@dataclass
class PrepareReport:
    proposed: int = 0
    rejected: int = 0
    skipped: int = 0
    failed: int = 0

    def summary(self) -> str:
        return (f"{self.proposed} reformulation(s) à valider, {self.rejected} écartée(s) par les garde-fous, "
                f"{self.skipped} déjà préparée(s), {self.failed} échec(s) du modèle.")


def prepare_rephrasings(db: Session, pack: Pack, pack_row: m.ChapterPack, svc: LlmService,
                        embedder: Embedder | None, *, limit: int | None = None, on_progress=None) -> PrepareReport:
    """Prépare une reformulation par texte d'indice qui n'en a pas encore (ni proposée, ni validée)."""
    report = PrepareReport()
    retriever = Retriever(db, pack, pack_row, None, embedder)
    level = (pack.manifest.level or {}).get("target", "collège")
    ladder_ids = dict(db.execute(select(m.HintLadder.code, m.HintLadder.id).where(
        m.HintLadder.pack_id == pack_row.id)).all())
    todo = [(h, f) for h in pack.hints.values() for f in FIELDS if (getattr(h, f, None) or "").strip()
            and h.id in ladder_ids]
    for h, f in todo:
        if limit is not None and report.proposed + report.rejected >= limit:
            break
        original = getattr(h, f).strip()
        exists = db.scalar(select(m.PreparedRephrasing.id).where(
            m.PreparedRephrasing.ladder_id == ladder_ids[h.id], m.PreparedRephrasing.field == f,
            m.PreparedRephrasing.source_hash == text_hash(original),
            m.PreparedRephrasing.status.in_(("proposed", "validated"))).limit(1))
        if exists:
            report.skipped += 1
            continue
        sources = _sources_for_ladder(retriever, h)
        block, ids = passages_block(sources)
        try:
            out, call = svc.run(PROMPT_ID, {"hint": original, "passages": block, "level": level})
        except (LlmUnavailable, LlmOutputInvalid):
            report.failed += 1
            db.commit()
            continue
        reason = guard(original, out.text, out.cited, ids)
        row = m.PreparedRephrasing(
            pack_id=pack_row.id, ladder_id=ladder_ids[h.id], field=f, source_text=original,
            source_hash=text_hash(original), text=out.text.strip(),
            sources=[s | {"id": sid, "cited": sid in out.cited} for sid, s in zip(ids, sources, strict=True)],
            status="rejected" if reason else "proposed", guard=reason, llm_call_id=call.id if call else None)
        db.add(row)
        db.flush()
        if reason:
            report.rejected += 1
        else:
            report.proposed += 1
        db.commit()  # le lot est long (plusieurs minutes par appel sur CPU) : chaque résultat est gardé
        if on_progress:
            on_progress(h, f, row, report)
    return report


def validated_for(db: Session, ladder_id, hint_text: str) -> m.PreparedRephrasing | None:
    """Reformulation validée d'un texte d'indice (le texte servi peut se terminer par une phrase ajoutée par
    le tuteur, « Tu as vu tous les indices… » : on reconnaît le texte du pack en tête)."""
    if ladder_id is None:
        return None
    rows = db.scalars(select(m.PreparedRephrasing).where(
        m.PreparedRephrasing.ladder_id == ladder_id, m.PreparedRephrasing.status == "validated")
        .order_by(m.PreparedRephrasing.decided_at.desc()))
    for r in rows:
        if hint_text.strip() == r.source_text or hint_text.strip().startswith(r.source_text):
            return r
    return None


def decide(db: Session, row: m.PreparedRephrasing, user: m.User, decision: str, text: str | None = None) -> None:
    """Décision de l'enseignant : valider, modifier (puis valider) ou rejeter. Journalisée (RG-T09)."""
    before = {"status": row.status, "text": row.text}
    if decision == "modify":
        if not text or not text.strip():
            raise ValueError("Texte vide")
        row.text, decision = text.strip(), "validate"
    row.status = {"validate": "validated", "reject": "rejected"}[decision]
    row.decided_by, row.decided_at = user.id, datetime.now(UTC)
    db.add(m.AuditLog(actor=f"user:{user.username}", action=f"prepared_rephrasing.{decision}",
                      object_type="prepared_rephrasing", object_id=row.id,
                      details={"before": before, "after": {"status": row.status, "text": row.text}}))


def rephrase_hint_request(db: Session, row: m.HintRequest, pack: Pack, act_code: str, svc_factory) -> dict[str, Any]:
    """Reformulation pour l'élève d'un indice déjà reçu. Ordre : déjà reformulé → reformulation validée par
    l'enseignant (instantané, sans modèle) → LLM en direct si un vrai modèle est configuré → texte du pack."""
    out: dict[str, Any] = {"id": str(row.id)}
    if row.rephrased_text:
        return out | {"text": row.rephrased_text, "rephrased": True}
    prepared = validated_for(db, row.ladder_id, row.text)
    if prepared is not None:
        row.rephrased_text = prepared.text
        return out | {"text": prepared.text, "rephrased": True,
                      "provenance": {"type": "ai", "prepared": True, "validated_by_teacher": True,
                                     "sources": [s for s in prepared.sources or [] if s.get("cited")]}}
    svc: LlmService = svc_factory()
    if svc.provider.name == "offline":
        return out | {"text": row.text, "rephrased": False,
                      "reason": "Aucun modèle de langage n'est configuré : voici l'indice d'origine."}
    act = pack.activity_or_item(act_code)
    sources = (row.details or {}).get("sources") or []
    block, ids = passages_block(sources)
    try:
        res, call = svc.run(PROMPT_ID, {"hint": row.text, "passages": block,
                                        "level": (pack.manifest.level or {}).get("target", "collège")})
    except LlmUnavailable:
        return out | {"text": row.text, "rephrased": False,
                      "reason": "Reformulation indisponible pour le moment : voici l'indice d'origine."}
    except LlmOutputInvalid:
        return out | {"text": row.text, "rephrased": False,
                      "reason": "Reformulation refusée : voici l'indice d'origine."}
    reason = guard(row.text, res.text, res.cited, ids, act.expected.get("solution"))
    if reason:
        return out | {"text": row.text, "rephrased": False,
                      "reason": "La reformulation n'a pas été retenue : voici l'indice d'origine.", "guard": reason}
    row.rephrased_text, row.llm_call_id = res.text.strip(), call.id if call else None
    return out | {"text": row.rephrased_text, "rephrased": True,
                  "provenance": {"type": "ai", "provider": call.provider if call else None,
                                 "model": call.model if call else None, "prepared": False,
                                 "sources": [s for sid, s in zip(ids, sources, strict=True) if sid in res.cited]}}
