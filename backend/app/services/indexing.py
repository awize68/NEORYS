"""Indexation des passages de cours pour la recherche (RAG) : un plongement par `ResourceChunk`.

  - quand : après l'import d'une ressource (tâche de fond), au chargement du cours d'un pack, ou à la
    demande (`python -m app.cli index-resources`) ;
  - quoi : chaque bloc qui n'est pas un titre, précédé du titre de sa section (le contexte aide la
    recherche : « Point de vigilance… » seul ne dit pas de quel chapitre il s'agit) ;
  - une seule fois par modèle : un passage déjà plongé par le modèle courant n'est pas recalculé.

L'indexation n'est jamais bloquante : si Ollama ne répond pas, les passages restent sans plongement, la
recherche s'appuie sur les liens du référentiel (app/ai/retrieval.py), et on relance plus tard.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.ai.embeddings import Embedder, EmbeddingUnavailable

log = logging.getLogger(__name__)


def section_titles(chunks: list[m.ResourceChunk]) -> dict[object, str]:
    """Titre de la section de chaque passage (dernier titre rencontré dans l'ordre du document)."""
    out, title = {}, ""
    for c in chunks:
        if c.kind == "heading":
            title = c.text.strip()
        out[c.id] = title
    return out


def passage_text(title: str, text: str) -> str:
    return f"{title}\n{text}".strip() if title and title != text else text.strip()


@dataclass
class IndexReport:
    resources: int = 0
    embedded: int = 0
    skipped: int = 0
    error: str | None = None

    def summary(self) -> str:
        line = (f"{self.resources} ressource(s), {self.embedded} passage(s) indexé(s), "
                f"{self.skipped} déjà à jour.")
        return line + (f" Interrompu : {self.error}" if self.error else "")


def index_resource(db: Session, res: m.Resource, embedder: Embedder, *, force: bool = False,
                   report: IndexReport | None = None) -> IndexReport:
    report = report or IndexReport()
    chunks = list(db.scalars(select(m.ResourceChunk).where(m.ResourceChunk.resource_id == res.id)
                             .order_by(m.ResourceChunk.order)))
    titles = section_titles(chunks)
    todo = [c for c in chunks if c.kind != "heading" and c.text.strip()
            and (force or c.embedding is None or c.embedding_model != embedder.model_id)]
    report.resources += 1
    report.skipped += sum(1 for c in chunks if c.kind != "heading") - len(todo)
    if not todo:
        return report
    vectors = embedder.embed([passage_text(titles[c.id], c.text) for c in todo])
    for c, v in zip(todo, vectors, strict=True):
        c.embedding, c.embedding_model = v, embedder.model_id
    report.embedded += len(todo)
    db.flush()
    return report


def index_all(db: Session, embedder: Embedder, *, force: bool = False, on_progress=None) -> IndexReport:
    """Toutes les ressources lisibles. S'arrête proprement (et le dit) si le modèle ne répond plus."""
    report = IndexReport()
    resources = list(db.scalars(select(m.Resource).where(m.Resource.processing_status != "failed")
                                .order_by(m.Resource.created_at)))
    for res in resources:
        try:
            index_resource(db, res, embedder, force=force, report=report)
        except EmbeddingUnavailable as exc:
            report.error = str(exc)
            break
        if on_progress:
            on_progress(res, report)
    return report


def try_index_resource(db: Session, res: m.Resource, embedder: Embedder) -> IndexReport:
    """Variante tolérante pour l'import : une panne du modèle n'empêche pas l'import du document."""
    try:
        return index_resource(db, res, embedder)
    except EmbeddingUnavailable as exc:
        log.warning("Indexation reportée pour %s : %s", res.code, exc)
        return IndexReport(resources=1, error=str(exc))
