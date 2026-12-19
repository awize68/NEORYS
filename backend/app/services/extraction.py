"""Module 2 — Analyse des ressources pédagogiques.

Chaîne : import (F2.1) -> lecture du texte et de la structure, sans IA (F2.2) -> extraction
pédagogique par l'IA, sortie validée par schéma (F2.3) -> vérification des citations par le code
(F2.4) -> rapprochement avec le référentiel (F2.5) -> décision de l'enseignant -> fusion dans le
référentiel avec provenance (RG-T01, RG-T02).

Principe : l'IA propose, elle ne décide jamais. Les propositions vivent dans `extracted_item`,
hors du référentiel ; le tuteur et l'analyse des réponses ne les voient pas (RG-T03). Seule une
décision de l'enseignant fait entrer un élément dans le référentiel.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import math
import re
import unicodedata
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models as m
from app.config import get_settings
from app.llm.prompts import (
    FOCUS_EXAMPLE,
    FOCUS_GROUPS,
    FOCUS_HELP,
    PROMPTS,
    DocumentExtraction,
    ExtractedElement,
)
from app.llm.provider import LlmOutputInvalid, LlmProvider, LlmService, LlmUnavailable
from app.models.referential import EXTRACTION_KINDS
from app.packs.loader import EXTRACTION_ORIGIN
from app.services.documents import SUPPORTED, DocumentUnreadable, locate_quote, parse_document

PROMPT_ID = "extract_course_structure"
FOCUSED_ID = "extract_focused"
"""Identifiant de la stratégie découpée dans `extraction_run` (les appels portent `extract_focused_<groupe>`)."""

# Type d'élément extrait -> table du référentiel où il peut être fusionné.
# Méthodes, exemples et exercices restent rattachés à la ressource (pas encore d'objet dédié ;
# les exercices deviendront des activités vérifiées par le moteur de domaine, F05).
KIND_TARGET: dict[str, type] = {
    "concept": m.Concept, "definition": m.Concept,
    "competency": m.Competency, "objective": m.Competency,
    "prerequisite": m.Prerequisite, "misconception": m.Misconception,
}
CODE_PREFIX = {m.Concept: "K", m.Competency: "C", m.Prerequisite: "P", m.Misconception: "M"}
TABLE_LABEL = {"concept": "notion", "competency": "compétence", "prerequisite": "prérequis",
               "misconception": "erreur type"}
LEXICAL_THRESHOLD = 0.6


class ExtractionError(Exception):
    pass


# =========================================================================== import (F2.1, F2.2)
@dataclass
class ImportResult:
    resource: m.Resource
    created: bool
    """False : le même fichier existait déjà dans ce cours (RG-M2-03, pas de doublon)."""


def import_resource(db: Session, course: m.Course, filename: str, data: bytes, user: m.User | None,
                    title: str | None = None) -> ImportResult:
    s = get_settings()
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED:
        raise DocumentUnreadable(f"Format non pris en charge : {ext or filename} (attendus : PDF, DOCX, MD)")
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise DocumentUnreadable(f"Fichier trop volumineux (plus de {s.max_upload_mb} Mo)")
    checksum = hashlib.sha256(data).hexdigest()
    from app.services.plans import resources_of

    # Documents de la classe ou partagés avec elle : le même fichier n'est jamais déposé deux fois.
    same = db.scalar(select(m.Resource).where(resources_of(course), m.Resource.checksum == checksum).limit(1))
    if same is not None:
        return ImportResult(same, False)

    # Versionnement : même nom de fichier dans le même cours = nouvelle version du même document.
    prev = db.scalar(select(m.Resource).where(resources_of(course),
                                              func.lower(m.Resource.original_filename) == filename.lower())
                     .order_by(m.Resource.version.desc()).limit(1))
    lineage = prev.lineage_id if prev and prev.lineage_id else uuid.uuid4()
    version = (prev.version + 1) if prev else 1

    rel = Path(checksum[:2]) / f"{checksum}{ext}"
    dest = Path(s.storage_dir) / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        dest.write_bytes(data)

    res = m.Resource(code=f"RES-{str(lineage)[:8].upper()}-v{version}", course_id=course.id,
                     pack_id=_course_pack_id(db, course), title=title or Path(filename).stem, mime_type=SUPPORTED[ext],
                     file_uri=f"storage://{rel.as_posix()}", checksum=checksum, version=version,
                     uploaded_by=user.id if user else None, uploaded_at=datetime.now(UTC),
                     processing_status="pending", lineage_id=lineage, original_filename=filename,
                     size_bytes=len(data), student_visible=bool(prev and prev.student_visible))
    db.add(res)
    db.flush()
    try:
        chunks = parse_document(data, ext)
    except DocumentUnreadable as exc:
        res.processing_status, res.error_message = "failed", str(exc)
        _audit(db, user, "resource.import_failed", res, {"error": str(exc)})
        return ImportResult(res, True)
    for k, c in enumerate(chunks):
        db.add(m.ResourceChunk(resource_id=res.id, order=k, kind=c.kind, anchor=c.anchor, text=c.text,
                               locator=c.locator))
    _audit(db, user, "resource.import", res, {"filename": filename, "version": version, "chunks": len(chunks),
                                               "previous_version": str(prev.id) if prev else None})
    db.flush()
    return ImportResult(res, True)


def resource_bytes(res: m.Resource) -> bytes:
    if not res.file_uri.startswith("storage://"):
        raise FileNotFoundError(res.file_uri)
    return (Path(get_settings().storage_dir) / res.file_uri.removeprefix("storage://")).read_bytes()


def _course_pack_id(db: Session, course: m.Course) -> uuid.UUID | None:
    return db.scalar(select(m.CoursePack.pack_id).where(m.CoursePack.course_id == course.id))


# =========================================================================== extraction (F2.3 - F2.5)
def chunks_of(db: Session, res: m.Resource) -> list[m.ResourceChunk]:
    return list(db.scalars(select(m.ResourceChunk).where(m.ResourceChunk.resource_id == res.id)
                           .order_by(m.ResourceChunk.order)))


KIND_FR = {"heading": "titre", "paragraph": "paragraphe", "list": "liste", "table": "tableau",
           "exercise": "exercice"}


def render_chunks(chunks: Sequence[Any]) -> str:
    return "\n".join(f"[{c.anchor}] ({KIND_FR.get(c.kind, c.kind)}) {c.text}" for c in chunks)


_COMPACT_PREFIX = {"heading": "# ", "list": "(liste) ", "exercise": "(exercice) ", "table": "(tableau) "}


def render_chunks_compact(chunks: Sequence[Any]) -> str:
    """Rendu court pour les modèles locaux : pas d'étiquette « (paragraphe) », blocs vides omis."""
    return "\n".join(f"[{c.anchor}] {_COMPACT_PREFIX.get(c.kind, '')}{c.text}" for c in chunks
                     if len(c.text.strip()) >= 3)


def referential_catalog(db: Session, pack_id: uuid.UUID | None) -> dict[str, dict[str, Any]]:
    """Objets du référentiel candidats au rapprochement : code -> {table, label, description, id}."""
    out: dict[str, dict[str, Any]] = {}
    if pack_id is None:
        return out
    for model in (m.Competency, m.Concept, m.Prerequisite, m.Misconception):
        for r in db.scalars(select(model).where(model.pack_id == pack_id, model.validation_status != "rejected")
                            .order_by(model.code)):
            desc = getattr(r, "description", None) or getattr(r, "definition", "") or ""
            out[r.code] = {"table": model.__tablename__, "label": r.label, "description": desc, "id": r.id,
                           "status": r.validation_status}
    return out


def render_catalog(catalog: dict[str, dict[str, Any]]) -> str:
    if not catalog:
        return "(référentiel vide)"
    lines = []
    for code, c in catalog.items():
        lines.append(f"{code} [{TABLE_LABEL[c['table']]}] {c['label']}")
    return "\n".join(lines)


def extraction_variables(title: str, level: str, chunks: Sequence[Any], catalog: dict[str, dict[str, Any]],
                         checksum: str | None) -> dict[str, Any]:
    """Variables du prompt ; `_replay_key` (empreinte du fichier) sert à rejouer un enregistrement hors ligne."""
    return {"title": title, "level": f"niveau {level}" if level else "niveau non précisé",
            "chunks": render_chunks(chunks), "catalog": render_catalog(catalog), "_replay_key": checksum}


# --------------------------------------------------------------------------- stratégies d'extraction
# `single` : un seul appel sur tout le document (Claude). `focused` : pour un petit modèle local,
# le document est découpé en morceaux et chaque morceau est interrogé trois fois, une par groupe de
# types d'éléments (référentiel, notions, activités), avec un schéma restreint. Plus d'appels, mais
# chacun est court et simple : un modèle de 4 à 8 milliards de paramètres s'en sort bien mieux.

@dataclass
class ExtractionStep:
    prompt_id: str
    variables: dict[str, Any]
    label: str


@dataclass
class ExtractionPlan:
    strategy: str
    prompt_id: str
    prompt_version: int
    steps: list[ExtractionStep] = field(default_factory=list)
    blocks: dict[str, tuple[str, str]] = field(default_factory=dict)
    """Ancre -> (type de bloc, texte) : sert au post-traitement des réponses d'un petit modèle."""
    catalog: dict[str, dict[str, Any]] = field(default_factory=dict)


def choose_strategy(provider: LlmProvider) -> str:
    wanted = get_settings().extraction_strategy.strip().lower()
    if wanted in ("single", "focused"):
        return wanted
    return "focused" if getattr(provider, "small_model", False) else "single"


def chunk_windows(chunks: Sequence[Any], max_chars: int) -> list[list[Any]]:
    """Le moins de morceaux possible (chaque morceau coûte trois appels), d'au plus `max_chars` caractères,
    de tailles équilibrées et coupés de préférence avant un titre."""
    sizes = [len(c.text) + 10 for c in chunks]
    count = max(1, math.ceil(sum(sizes) / max_chars))
    target = sum(sizes) / count
    windows: list[list[Any]] = [[]]
    size = 0
    for c, n in zip(chunks, sizes, strict=True):
        cur = windows[-1]
        if cur and (size + n > max_chars or (c.kind == "heading" and size > 0.8 * target and len(windows) < count)):
            windows.append([])
            size = 0
        windows[-1].append(c)
        size += n
    return [w for w in windows if w]


def plan_extraction(provider: LlmProvider, title: str, level: str, chunks: Sequence[Any],
                    catalog: dict[str, dict[str, Any]], checksum: str | None) -> ExtractionPlan:
    strategy = choose_strategy(provider)
    if strategy == "single":
        return ExtractionPlan("single", PROMPT_ID, PROMPTS[PROMPT_ID].version, [ExtractionStep(
            PROMPT_ID, extraction_variables(title, level, chunks, catalog, checksum), "document entier")])
    version = max(PROMPTS[f"{FOCUSED_ID}_{g}"].version for g in FOCUS_GROUPS)
    windows = chunk_windows(chunks, get_settings().extraction_window_chars)
    # référentiel complet (toutes tables) : il fait partie du préfixe commun à tous les appels
    compact_catalog = "; ".join(f"{code} {c['label']}" for code, c in catalog.items()) or "aucun"
    steps = []
    for i, window in enumerate(windows, start=1):
        for group, kinds in FOCUS_GROUPS.items():
            steps.append(ExtractionStep(f"{FOCUSED_ID}_{group}", {
                "title": title, "level": f"niveau {level}" if level else "niveau non précisé",
                "chunks": render_chunks_compact(window),
                "kinds_help": "\n".join(f"- {FOCUS_HELP[k]}" for k in kinds),
                "catalog": compact_catalog,
                "example": FOCUS_EXAMPLE[group],
                "_replay_key": f"{checksum}-{group}-w{i}" if checksum else None,
            }, f"morceau {i}/{len(windows)}, {group}"))
    return ExtractionPlan("focused", FOCUSED_ID, version, steps, {c.anchor: (c.kind, c.text) for c in chunks}, catalog)


# --------------------------------------------------------------------------- post-traitement (petits modèles)
# Règles DÉTERMINISTES appliquées aux propositions d'un petit modèle, avant toute décision de l'enseignant.
# Elles corrigent les dérives observées sur qwen3.5:9b (28 « compétences » pour 6 attendues) : titres pris pour
# des compétences, énoncés d'exercices, propriétés. Rien n'est validé ici : on ne fait que mieux trier.
_SECTION_WORDS = {"objectif", "objectifs", "competence", "competences", "chapitre", "exercice", "exercices",
                  "rappel", "rappels", "vocabulaire", "methode", "exemple", "exemples", "propriete", "definition",
                  "sommaire", "introduction", "bilan"}
_MATH = re.compile(r"\d|[=<>≤≥≠]")
_INFINITIVE = re.compile(r"^(?:savoir\s+)?(\w+(?:er|ir|re|oir))\b", re.I)
# Un intitulé qui décrit une ERREUR est une erreur type, quel que soit le groupe qui l'a produit
# (essai réel n° 3 : « Transposer un terme sans changement de signe » rangé en compétence,
# « Erreur de signe lors de la division… » en notion). Testé sur le texte sans accents.
_ERROR_CUES = re.compile(r"\b(erreur|oubli|oublier|sans chang\w*|au lieu d\w*|a eviter|inversion|confond\w*|"
                         r"piege|mauvais\w*|mal|non \w+ee?s?)\b")
_TRAILING_PAREN = re.compile(r"\s*\([^)]*\)\s*$")


def _plain(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def normalize_small_model_element(data: dict[str, Any], blocks: dict[str, tuple[str, str]]) -> dict[str, Any] | None:
    """Reclasse ou écarte une compétence / un objectif mal formé. Renvoie None pour écarter."""
    # 0. une erreur décrite comme telle est une erreur type (compétence, objectif, notion ou définition)
    if data["kind"] in ("competency", "objective", "concept", "definition") and _ERROR_CUES.search(
            _plain(data["label"])):
        code = data.get("match_code")
        return {**data, "kind": "misconception", "label": _TRAILING_PAREN.sub("", data["label"]).strip(),
                "match_code": code if code and code.upper().startswith("M") else None}
    if data["kind"] not in ("competency", "objective"):
        return data
    label = data["label"].strip()
    plain = _plain(label)
    block_kind, block_text = blocks.get(data.get("source_block", "").strip().strip("[]"), ("", ""))
    headings = {_plain(t) for k, t in blocks.values() if k == "heading"}
    words = plain.split()
    # 1. un titre de section n'est pas une compétence
    if (not words or plain in headings or label.endswith(":")
            or (words[0] in _SECTION_WORDS and len(words) <= 4)):
        return None
    # 2. un énoncé chiffré ou tiré d'un exercice est un exercice (ou un exemple résolu)
    if block_kind == "exercise" or _MATH.search(label):
        kind = "example" if _plain(block_text).startswith("exemple") else "exercise"
        return {**data, "kind": kind, "match_code": None}
    # 3. pas de verbe à l'infinitif en tête : c'est une notion ou une propriété, pas un savoir-faire
    if not _INFINITIVE.match(plain):
        code = data.get("match_code")
        return {**data, "kind": "concept", "match_code": code if code and code.upper().startswith("K") else None}
    return data


def group_competencies(elements: list[ExtractedElement], threshold: float = 0.75) -> list[ExtractedElement]:
    """Une seule compétence proposée par code du référentiel, et pas deux compétences nouvelles quasi identiques."""
    out: list[ExtractedElement] = []
    codes: set[str] = set()
    labels: list[str] = []
    for e in elements:
        if e.kind == "competency":
            if e.match_code:
                if e.match_code in codes:
                    continue
                codes.add(e.match_code)
            elif any(similarity(e.label, other) >= threshold for other in labels):
                continue
            labels.append(e.label)
        out.append(e)
    return out


def group_misconceptions(elements: list[ExtractedElement],
                         catalog: dict[str, dict[str, Any]]) -> list[ExtractedElement]:
    """Une seule erreur type proposée par code du référentiel (code de l'IA contrôlé, sinon lexical)."""
    out: list[ExtractedElement] = []
    codes: set[str] = set()
    for e in elements:
        if e.kind == "misconception":
            code, _, _ = resolve_match(e.kind, e.label, e.content, e.match_code, catalog)
            if code:
                if code in codes:
                    continue
                codes.add(code)
        out.append(e)
    return out


@dataclass
class PlanResult:
    extraction: DocumentExtraction
    last_call: m.LlmCall | None
    model: str | None
    skipped: list[str]
    truncated: list[str] = field(default_factory=list)
    """Appels dont la réponse a été coupée : seuls leurs éléments complets ont été gardés."""


def run_plan(llm: LlmService, plan: ExtractionPlan,
             on_step: Callable[[int, int], None] | None = None) -> PlanResult:
    """Exécute les appels du plan. En mode découpé, un appel dont la sortie reste invalide après
    réparation est sauté (signalé) ; une indisponibilité du modèle interrompt tout."""
    elements: list[ExtractedElement] = []
    seen: set[tuple[str, str]] = set()
    skipped: list[str] = []
    truncated: list[str] = []
    last_call, model = None, None
    total = len(plan.steps)
    for k, step in enumerate(plan.steps):
        if on_step:
            on_step(k, total)
        try:
            out, call = llm.run(step.prompt_id, step.variables)
        except LlmOutputInvalid as exc:
            if plan.strategy == "single":
                raise
            skipped.append(f"{step.label} : {exc}")
            continue
        last_call, model = call or last_call, llm.last_model or model
        if llm.last_truncated:
            truncated.append(f"{step.label} : réponse coupée, {len(out.elements)} élément(s) gardé(s)")  # type: ignore[attr-defined]
        group = step.prompt_id.removeprefix(f"{FOCUSED_ID}_")
        for e in out.elements:  # type: ignore[attr-defined]
            data = e.model_dump()
            if plan.strategy == "focused":
                data.setdefault("rationale", f"Extraction découpée ({group}, {step.label.split(',')[0]}).")
            if plan.strategy == "focused":
                data = normalize_small_model_element(data, plan.blocks)
                if data is None:
                    continue
            # en mode découpé, un même élément revient souvent d'un morceau à l'autre : on garde le premier
            key = (data["kind"], " ".join(sorted(_tokens(data["label"]))) or data["label"].strip().lower())
            if plan.strategy == "focused" and key in seen:
                continue
            seen.add(key)
            elements.append(ExtractedElement.model_validate(data))
    if on_step:
        on_step(total, total)
    if plan.strategy == "focused":
        elements = group_competencies(elements)
        elements = group_misconceptions(elements, plan.catalog)
    if plan.strategy == "focused" and len(skipped) == total:
        raise LlmOutputInvalid("aucun appel n'a produit de sortie valide : " + skipped[0])
    return PlanResult(DocumentExtraction(elements=elements), last_call, model, skipped, truncated)


def latest_run(db: Session, res: m.Resource) -> m.ExtractionRun | None:
    return db.scalar(select(m.ExtractionRun).where(m.ExtractionRun.resource_id == res.id)
                     .order_by(m.ExtractionRun.created_at.desc()).limit(1))


def extract_resource(db: Session, res: m.Resource, llm: LlmService, user: m.User | None = None,
                     force: bool = False, on_progress: Callable[[], None] | None = None) -> m.ExtractionRun:
    """Lance l'extraction sur une version de ressource. Idempotent (RG-M2-03) sauf `force`.

    `on_progress` est appelé après chaque appel au modèle (la tâche de fond y valide la transaction,
    pour que l'interface affiche l'avancement d'une extraction locale de plusieurs minutes)."""
    chunks = chunks_of(db, res)
    if not chunks:
        raise ExtractionError("Ressource sans texte : rien à extraire.")
    catalog = referential_catalog(db, res.pack_id)
    pack = db.get(m.ChapterPack, res.pack_id) if res.pack_id else None
    level = (pack.level or {}).get("target", "") if pack else ""
    plan = plan_extraction(llm.provider, res.title, level, chunks, catalog, res.checksum)
    if not force:
        done = db.scalar(select(m.ExtractionRun).where(
            m.ExtractionRun.resource_id == res.id, m.ExtractionRun.status == "succeeded",
            m.ExtractionRun.prompt_id == plan.prompt_id, m.ExtractionRun.prompt_version == plan.prompt_version)
            .order_by(m.ExtractionRun.created_at.desc()).limit(1))
        if done is not None:
            return done

    run = m.ExtractionRun(resource_id=res.id, prompt_id=plan.prompt_id, prompt_version=plan.prompt_version,
                          provider=llm.provider.name, status="running", requested_by=user.id if user else None,
                          steps_done=0, steps_total=len(plan.steps))
    db.add(run)
    res.processing_status, res.error_message = "extracting", None
    db.flush()

    def step(done: int, total: int) -> None:
        run.steps_done, run.steps_total = done, total
        db.flush()
        if on_progress:
            on_progress()

    try:
        result = run_plan(llm, plan, step)
    except (LlmUnavailable, LlmOutputInvalid) as exc:
        run.status, run.error, run.finished_at = "failed", str(exc), datetime.now(UTC)
        res.processing_status, res.error_message = "failed", f"Extraction impossible : {exc}"
        _audit(db, user, "resource.extraction_failed", res, {"error": str(exc), "run": str(run.id)})
        db.flush()
        return run

    if force:
        _supersede_pending(db, res, run)
    run.llm_call_id = result.last_call.id if result.last_call else None
    run.model = result.model
    notes = []
    if result.skipped:
        notes.append(f"{len(result.skipped)} appel(s) sur {len(plan.steps)} sans sortie valide, ignoré(s) : "
                     + " | ".join(result.skipped))
    if result.truncated:
        notes.append(f"{len(result.truncated)} réponse(s) coupée(s) au plafond de jetons : "
                     + " | ".join(result.truncated))
    if notes:
        run.error = " ; ".join(notes)[:4000]
    items = build_items(result.extraction, chunks, catalog)
    for k, it in enumerate(items):
        it.run_id, it.resource_id, it.order = run.id, res.id, k
        db.add(it)
    run.status, run.item_count, run.finished_at = "succeeded", len(items), datetime.now(UTC)
    res.processing_status = "extracted" if items else "validated"
    _audit(db, user, "resource.extraction", res, {"run": str(run.id), "items": len(items), "strategy": plan.strategy,
                                                   "calls": len(plan.steps), "skipped": len(result.skipped),
                                                   "usage": dict(llm.usage),
                                                   "unsourced": sum(1 for i in items if not i.sourced)})
    db.flush()
    return run


def _supersede_pending(db: Session, res: m.Resource, run: m.ExtractionRun) -> None:
    """Nouvelle extraction forcée : les propositions encore en attente de l'ancienne sont écartées (conservées)."""
    for it in db.scalars(select(m.ExtractedItem).where(m.ExtractedItem.resource_id == res.id,
                                                       m.ExtractedItem.status.in_(("proposed", "to_review")))):
        db.add(m.Validation(object_type="extracted_item", object_id=it.id, object_version=1, decision="reject",
                            comment=f"Remplacé par l'extraction {run.id}", before={"status": it.status},
                            after={"status": "rejected"}))
        it.status, it.decided_at = "rejected", datetime.now(UTC)


def build_items(out: DocumentExtraction, chunks: Sequence[Any],
                catalog: dict[str, dict[str, Any]]) -> list[m.ExtractedItem]:
    """Transforme la sortie validée du LLM en propositions : citation vérifiée, rapprochement contrôlé."""
    by_anchor = {c.anchor: c for c in chunks}
    items = []
    for e in out.elements:
        chunk, span = None, None
        claimed = by_anchor.get(e.source_block.strip().strip("[]"))
        if claimed is not None:
            span = locate_quote(e.source_quote, claimed.text)
            chunk = claimed if span else None
        if span is None:  # citation introuvable dans le bloc annoncé : on la cherche partout
            for c in chunks:
                span = locate_quote(e.source_quote, c.text)
                if span:
                    chunk = c
                    break
        code, method, score = resolve_match(e.kind, e.label, e.content, e.match_code, catalog)
        items.append(m.ExtractedItem(
            kind=e.kind, label=e.label.strip(), content=e.content.strip(), rationale=e.rationale,
            source_chunk_id=chunk.id if chunk else None,
            source_anchor=chunk.anchor if chunk else (claimed.anchor if claimed else None),
            source_quote=chunk.text[span[0]:span[1]] if chunk and span else e.source_quote,
            source_start=span[0] if span else None, source_end=span[1] if span else None,
            sourced=chunk is not None, match_code=code, match_method=method, match_score=score,
            status="proposed"))
    return items


# --------------------------------------------------------------------------- rapprochement (F2.5)
_STOP = {"le", "la", "les", "l", "un", "une", "des", "de", "du", "d", "et", "ou", "a", "au", "aux", "en", "sur",
         "par", "pour", "dans", "avec", "son", "sa", "ses", "se", "s", "qu", "que", "qui", "je", "sais", "est"}


def _tokens(text: str) -> set[str]:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    out = set()
    for w in re.findall(r"[a-z0-9]+", t):
        if w in _STOP or len(w) < 2:
            continue
        for suf in ("ations", "ation", "ements", "ement", "es", "s", "x", "e"):
            if len(w) > len(suf) + 3 and w.endswith(suf):
                w = w[: -len(suf)]
                break
        out.add(w)
    return out


def similarity(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    dice = 2 * len(ta & tb) / (len(ta) + len(tb)) if ta and tb else 0.0
    ratio = difflib.SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio()
    return round(max(dice, ratio * 0.9), 3)


def resolve_match(kind: str, label: str, content: str, ai_code: str | None,
                  catalog: dict[str, dict[str, Any]]) -> tuple[str | None, str | None, float | None]:
    """Code d'un objet existant du référentiel, contrôlé : bonne table, code existant.

    Le code proposé par l'IA n'est retenu que s'il existe et désigne le bon type d'objet ; sinon on
    tente un rapprochement lexical. Dans tous les cas, c'est une PROPOSITION que l'enseignant tranche.
    """
    target = KIND_TARGET.get(kind)
    if target is None:
        return None, None, None
    table = target.__tablename__
    cands = {c: v for c, v in catalog.items() if v["table"] == table}
    if ai_code and ai_code.strip() in cands:
        code = ai_code.strip()
        return code, "ai", similarity(label, cands[code]["label"])
    best, best_score = None, 0.0
    for c, v in cands.items():
        sc = max(similarity(label, v["label"]), similarity(f"{label} {content}", f"{v['label']} {v['description']}"))
        if sc > best_score:
            best, best_score = c, sc
    if best and best_score >= LEXICAL_THRESHOLD:
        return best, "lexical", best_score
    return None, None, None


# =========================================================================== décision de l'enseignant
class DecisionRefused(Exception):
    pass


def _snapshot(it: m.ExtractedItem) -> dict[str, Any]:
    return {"kind": it.kind, "label": it.label, "content": it.content, "match_code": it.match_code,
            "status": it.status}


def decide_item(db: Session, it: m.ExtractedItem, decision: str, user: m.User, *, label: str | None = None,
                content: str | None = None, kind: str | None = None, target_code: str | None = None,
                as_new: bool = False, confirm_unsourced: bool = False, comment: str | None = None) -> m.ExtractedItem:
    """validate | modify | reject | to_review. Valider (ou modifier) fusionne l'élément dans le référentiel."""
    if decision not in ("validate", "modify", "reject", "to_review"):
        raise DecisionRefused(f"Décision inconnue : {decision}")
    if it.status == "validated" and decision in ("validate", "modify"):
        raise DecisionRefused("Élément déjà validé et fusionné dans le référentiel.")
    res = db.get(m.Resource, it.resource_id)
    before = _snapshot(it)

    if decision in ("validate", "modify"):
        if decision == "modify":
            if it.original is None:
                it.original = before
            if kind is not None:
                if kind not in EXTRACTION_KINDS:
                    raise DecisionRefused(f"Type d'élément inconnu : {kind}")
                it.kind = kind
            if label is not None:
                if not label.strip():
                    raise DecisionRefused("L'intitulé ne peut pas être vide.")
                it.label = label.strip()
            if content is not None:
                it.content = content.strip()
            changed = {k: v for k, v in _snapshot(it).items() if before.get(k) != v}
            it.edited = it.edited or bool(changed)
        if not it.sourced and not confirm_unsourced:
            raise DecisionRefused("Élément non sourcé : la citation n'a pas été retrouvée dans le document. "
                                  "Confirmez explicitement pour le valider (RG-M2-02).")
        catalog = referential_catalog(db, res.pack_id)
        if as_new:
            it.match_code, it.match_method, it.match_score = None, "teacher", None
        elif target_code is not None:
            target = KIND_TARGET.get(it.kind)
            if target is None or target_code not in catalog or catalog[target_code]["table"] != target.__tablename__:
                raise DecisionRefused(f"{target_code} n'est pas un objet compatible du référentiel.")
            it.match_code, it.match_method, it.match_score = target_code, "teacher", None
        elif it.match_code and it.match_code not in catalog:
            it.match_code, it.match_method = None, None  # l'objet visé a disparu entre-temps
        _merge(db, it, res, catalog, user)
        it.status = "validated"
    elif decision == "reject":
        it.status = "rejected"
    else:
        it.status = "to_review"
    it.decided_by, it.decided_at = user.id, datetime.now(UTC)
    db.add(m.Validation(object_type="extracted_item", object_id=it.id, object_version=1, decision=decision,
                        actor_id=user.id, comment=comment, before=before, after=_snapshot(it)))
    _audit(db, user, f"extracted_item.{decision}", res, {"item": str(it.id), "merged": it.merged_code})
    _refresh_resource_status(db, res)
    db.flush()
    return it


def _merge(db: Session, it: m.ExtractedItem, res: m.Resource, catalog: dict[str, dict[str, Any]],
           user: m.User) -> None:
    target = KIND_TARGET.get(it.kind)
    if target is None:
        # méthode, exemple, exercice : validés comme annotations de la ressource
        it.merged_object_type, it.merged_object_id, it.merged_code = None, None, None
        return
    table = target.__tablename__
    if it.match_code:
        obj_id = catalog[it.match_code]["id"]
        code = it.match_code
    else:
        if res.pack_id is None:
            raise DecisionRefused("Ce cours n'a pas de référentiel (pack) où fusionner l'élément.")
        code = _next_code(db, target, res.pack_id)
        run = db.get(m.ExtractionRun, it.run_id)
        fields: dict[str, Any] = {"label": it.label}
        if target is m.Concept:
            fields["definition"] = it.content
        else:
            fields["description"] = it.content
        obj = target(pack_id=res.pack_id, code=code, version=1, provenance_type="ai",
                     provenance_ref=f"{res.code}#{it.source_anchor}" if it.source_anchor else res.code,
                     provenance_detail={"origin": EXTRACTION_ORIGIN, "extracted_item": str(it.id),
                                        "extraction_run": str(run.id) if run else None,
                                        "llm_call": str(run.llm_call_id) if run and run.llm_call_id else None,
                                        "model": run.model if run else None,
                                        "prompt": f"{run.prompt_id}@v{run.prompt_version}" if run else None,
                                        "edited_by_teacher": it.edited},
                     validation_status="validated", created_by=user.id, **fields)
        db.add(obj)
        db.flush()
        snap = json.loads(json.dumps({"code": code, **fields, "source": obj.provenance_ref}, default=str))
        db.add(m.ContentRevision(object_type=table, object_id=obj.id, version=1, snapshot=snap))
        db.add(m.Validation(object_type=table, object_id=obj.id, object_version=1, decision="validate",
                            actor_id=user.id, comment=f"Créé depuis l'élément extrait {it.id}", before=None,
                            after=snap))
        obj_id = obj.id
    it.merged_object_type, it.merged_object_id, it.merged_code = table, obj_id, code
    exists = db.scalar(select(m.ReferentialSource).where(
        m.ReferentialSource.object_type == table, m.ReferentialSource.object_id == obj_id,
        m.ReferentialSource.chunk_id == it.source_chunk_id))
    if exists is None or it.source_chunk_id is None:
        db.add(m.ReferentialSource(object_type=table, object_id=obj_id, resource_id=res.id,
                                   chunk_id=it.source_chunk_id, extracted_item_id=it.id, quote=it.source_quote))
    from app.api.common import invalidate_pack_cache

    invalidate_pack_cache()


def _next_code(db: Session, model: type, pack_id: uuid.UUID) -> str:
    prefix = CODE_PREFIX[model]
    found = [mt.group(1) for c in db.scalars(select(model.code).where(model.pack_id == pack_id))
             if (mt := re.fullmatch(rf"{prefix}(\d+)", c))]
    width = max((len(d) for d in found), default=2)  # même gabarit que le pack (C1, K01...)
    return f"{prefix}{max((int(d) for d in found), default=0) + 1:0{width}d}"


def _refresh_resource_status(db: Session, res: m.Resource) -> None:
    if res.processing_status not in ("extracted", "validated"):
        return
    db.flush()
    pending = db.scalar(select(func.count()).select_from(m.ExtractedItem).where(
        m.ExtractedItem.resource_id == res.id, m.ExtractedItem.status.in_(("proposed", "to_review"))))
    res.processing_status = "extracted" if pending else "validated"


def _audit(db: Session, user: m.User | None, action: str, res: m.Resource, details: dict) -> None:
    db.add(m.AuditLog(actor=f"user:{user.id}" if user else "system", action=action, object_type="resource",
                      object_id=res.id, details=details))
