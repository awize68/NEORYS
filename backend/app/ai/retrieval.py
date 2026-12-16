"""Recherche dans les cours validés (RAG) : quel passage du cours parle de cette difficulté ?

Recherche hybride, la STRUCTURE d'abord :

  1. liens du référentiel (gratuits et exacts) : une erreur type vise des compétences, qui mobilisent des
     notions ; notions et fiches méthodes ont une provenance « document#ancre » (`course.md#2-transformations`
     pour le pack, `RES-…#b015` pour un élément extrait puis validé), et `referential_source` relie les
     éléments validés par l'enseignant à leur passage ;
  2. similarité des plongements (pgvector), pour classer ces passages et compléter quand il n'y a pas de lien.

Périmètre (RG-T03) : uniquement le cours de référence du pack et les ressources du cours au statut
`validated`. La requête est construite PAR LE CODE à partir du référentiel (libellé, description, cause
probable de l'erreur type), jamais avec un texte d'élève : elle est stable, donc mise en cache.

Aucun appel au LLM ici. Chaque passage renvoyé porte sa provenance (RG-T01).
"""
from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import models as m
from app.ai.embeddings import Embedder, EmbeddingUnavailable
from app.packs.schema import Activity, Pack
from app.services.indexing import section_titles

log = logging.getLogger(__name__)

EXCERPT_CHARS = 600


@dataclass
class Passage:
    resource_code: str
    resource_title: str
    anchor: str
    title: str
    """Titre de la section (« 2. Transformer une équation »)."""
    text: str
    score: float = 0.0
    found_by: Literal["link", "vector"] = "link"
    via: list[str] = field(default_factory=list)
    """Objets du référentiel qui ont mené à ce passage (« M01 → C2 → K05 »)."""

    def as_dict(self) -> dict[str, Any]:
        return {"resource": self.resource_code, "resource_title": self.resource_title, "anchor": self.anchor,
                "title": self.title, "text": self.text, "score": round(self.score, 3), "found_by": self.found_by,
                "via": self.via}


def scope_resources(db: Session, pack_row: m.ChapterPack, course: m.Course | None) -> list[m.Resource]:
    """Ressources consultables : cours de référence du pack + ressources validées du cours."""
    cond = [m.Resource.code == f"{pack_row.code}:course"]
    if course is not None:
        from app.services.plans import resources_of

        cond.append(resources_of(course) & (m.Resource.processing_status == "validated"))
    return list(db.scalars(select(m.Resource).where(or_(*cond))))


# --------------------------------------------------------------------------- requêtes construites par le code
def object_query(p: Pack, kind: str, code: str) -> str:
    """Texte de la requête pour un objet du référentiel : stable, donc mis en cache."""
    if kind == "misconception":
        mc = p.misconceptions[code]
        return " ".join(x for x in (mc.label, mc.description, mc.likely_cause) if x)
    if kind == "competency":
        c = p.competencies[code]
        return " ".join([c.label, c.description, *c.observable_criteria])
    if kind == "concept":
        k = p.concepts[code]
        return f"{k.label}. {k.definition}"
    raise LookupError(kind)


def linked_refs(p: Pack, kind: str, code: str) -> dict[tuple[str, str], list[str]]:
    """(document, ancre) → chemin dans le référentiel, en suivant erreur type → compétences → notions,
    et compétence → fiches méthodes."""
    out: dict[tuple[str, str], list[str]] = {}

    def add(ref: str | None, path: list[str]) -> None:
        if ref and "#" in ref:
            doc, anchor = ref.split("#", 1)
            out.setdefault((doc.strip(), anchor.strip()), path)

    comps = p.misconceptions[code].competencies if kind == "misconception" else (
        [code] if kind == "competency" else [])
    head = [code] if kind == "misconception" else []
    if kind == "concept":
        add(p.concepts[code].source_ref, [code])
    for c in comps:
        for k in p.competencies[c].concepts:
            if k in p.concepts:
                add(p.concepts[k].source_ref, [*head, c, k])
        for mt in p.methods.values():
            if c in mt.competencies:
                add(mt.source_ref, [*head, c, mt.id])
    return out


def clean_markdown(text: str) -> str:
    """Retire les marques d'emphase (**gras**, *italique*) pour l'affichage d'un extrait."""
    return re.sub(r"\*{1,2}([^*\n]+?)\*{1,2}", r"\1", text)


class Retriever:
    def __init__(self, db: Session, pack: Pack, pack_row: m.ChapterPack, course: m.Course | None,
                 embedder: Embedder | None):
        self.db, self.pack, self.pack_row, self.embedder = db, pack, pack_row, embedder
        self.resources = {r.id: r for r in scope_resources(db, pack_row, course)}
        self.by_code = {self._doc_name(r): r for r in self.resources.values()}
        self._chunks: list[m.ResourceChunk] | None = None
        self.hide: str | None = None
        """Énoncé (forme compacte) de l'exercice en cours : un bloc qui le contient n'est jamais montré."""

    def hide_problem_of(self, activity: Activity | None) -> Retriever:
        rel = ((activity.math or {}).get("relation") if activity else None)
        self.hide = _compact(rel) if rel else None
        return self

    def _doc_name(self, r: m.Resource) -> str:
        return "course.md" if r.code == f"{self.pack_row.code}:course" else (r.code or str(r.id))

    @property
    def chunks(self) -> list[m.ResourceChunk]:
        if self._chunks is None:
            self._chunks = list(self.db.scalars(
                select(m.ResourceChunk).where(m.ResourceChunk.resource_id.in_(list(self.resources)))
                .order_by(m.ResourceChunk.resource_id, m.ResourceChunk.order))) if self.resources else []
        return self._chunks

    def query_for(self, kind: str, code: str) -> str:
        return object_query(self.pack, kind, code)

    def linked_refs(self, kind: str, code: str) -> dict[tuple[str, str], list[str]]:
        return linked_refs(self.pack, kind, code)

    def _referential_source_chunks(self, kind: str, code: str) -> list[tuple[uuid.UUID, list[str]]]:
        """Passages reliés par l'enseignant lors de la validation d'un élément extrait (module 2)."""
        p = self.pack
        targets: list[tuple[type, str, list[str]]] = []
        if kind == "misconception":
            targets.append((m.Misconception, code, [code]))
            comps = p.misconceptions[code].competencies
        else:
            comps = [code] if kind == "competency" else []
        for c in comps:
            targets.append((m.Competency, c, [c]))
            targets += [(m.Concept, k, [c, k]) for k in p.competencies[c].concepts]
        out = []
        for model, c, path in targets:
            oid = self.db.scalar(select(model.id).where(model.pack_id == self.pack_row.id, model.code == c))
            if oid is None:
                continue
            for chunk_id in self.db.scalars(select(m.ReferentialSource.chunk_id).where(
                    m.ReferentialSource.object_id == oid, m.ReferentialSource.chunk_id.is_not(None))):
                out.append((chunk_id, path))
        return out

    # ------------------------------------------------------------------ recherche
    def for_object(self, kind: Literal["misconception", "competency", "concept"], code: str,
                   k: int = 2, fill: bool = True) -> list[Passage]:
        """Passages du cours pour une erreur type, une compétence ou une notion. Ordre : liens par la
        première compétence de l'erreur type d'abord, puis similarité ; `fill` complète par la similarité seule."""
        chunks = self.chunks
        if not chunks:
            return []
        groups = self._group(chunks)
        linked: dict[tuple[uuid.UUID, str], list[str]] = {}
        for (doc, anchor), path in self.linked_refs(kind, code).items():
            res = self.by_code.get(doc)
            if res is not None and (res.id, anchor) in groups:
                linked.setdefault((res.id, anchor), path)
        anchor_of = {c.id: (c.resource_id, c.anchor) for c in chunks}
        for chunk_id, path in self._referential_source_chunks(kind, code):
            if chunk_id in anchor_of:
                linked.setdefault(anchor_of[chunk_id], path)

        scores = self._vector_scores(self.query_for(kind, code), chunks)
        comps = self.pack.misconceptions[code].competencies if kind == "misconception" else []

        def comp_rank(path: list[str]) -> int:
            return next((i for i, c in enumerate(comps) if c in path), len(comps))

        out = [p for key, path in linked.items()
               if (p := self._passage(key, groups[key], scores.get(key, 0.0), "link", path))]
        out.sort(key=lambda p: (comp_rank(p.via), -p.score, p.resource_code, p.anchor))
        if fill and len(out) < k and scores:  # compléter par la similarité seule
            seen = set(linked)
            for key, sc in sorted(scores.items(), key=lambda kv: -kv[1]):
                if key not in seen and (p := self._passage(key, groups[key], sc, "vector", [])):
                    out.append(p)
                if len(out) >= k:
                    break
        return out[:k]

    def search(self, query: str, k: int = 3) -> list[Passage]:
        """Similarité seule (question libre, évaluation du modèle de plongement)."""
        chunks = self.chunks
        groups = self._group(chunks)
        scores = self._vector_scores(query, chunks)
        out = [p for key, sc in sorted(scores.items(), key=lambda kv: -kv[1])
               if (p := self._passage(key, groups[key], sc, "vector", []))]
        return out[:k]

    def _vector_scores(self, query: str, chunks: list[m.ResourceChunk]) -> dict[tuple[uuid.UUID, str], float]:
        """Meilleure similarité cosinus par (ressource, ancre), parmi les passages plongés par le modèle
        courant. pgvector calcule la distance ; vide si le modèle est indisponible."""
        if self.embedder is None or not self.resources:
            return {}
        try:
            q = self.embedder.embed_query(query)
        except EmbeddingUnavailable as exc:
            log.warning("Recherche par similarité indisponible : %s", exc)
            return {}
        dist = m.ResourceChunk.embedding.cosine_distance(q)
        rows = self.db.execute(
            select(m.ResourceChunk.resource_id, m.ResourceChunk.anchor, dist.label("d"))
            .where(m.ResourceChunk.resource_id.in_(list(self.resources)),
                   m.ResourceChunk.embedding_model == self.embedder.model_id,
                   m.ResourceChunk.embedding.is_not(None))
            .order_by(dist).limit(50))
        out: dict[tuple[uuid.UUID, str], float] = {}
        for rid, anchor, d in rows:
            out.setdefault((rid, anchor or ""), 1.0 - float(d))
        return out

    @staticmethod
    def _group(chunks: list[m.ResourceChunk]) -> dict[tuple[uuid.UUID, str], list[m.ResourceChunk]]:
        groups: dict[tuple[uuid.UUID, str], list[m.ResourceChunk]] = {}
        for c in chunks:
            groups.setdefault((c.resource_id, c.anchor or ""), []).append(c)
        return groups

    def _passage(self, key, group: list[m.ResourceChunk], score: float, found_by, via) -> Passage | None:
        res = self.resources[key[0]]
        titles = section_titles([c for c in self.chunks if c.resource_id == res.id])
        blocks = [c.text for c in group if c.kind != "heading" and not (self.hide and self.hide in _compact(c.text))]
        if not blocks:
            return None
        body = clean_markdown("\n\n".join(blocks).strip())
        heading = next((c.text for c in group if c.kind == "heading"), None) or titles.get(group[0].id, "")
        if len(body) > EXCERPT_CHARS:
            body = body[:EXCERPT_CHARS].rsplit(" ", 1)[0] + " …"
        return Passage(self._doc_name(res), res.title, key[1], heading, body, score, found_by, via)


# --------------------------------------------------------------------------- pour le tuteur
def _compact(text: str) -> str:
    return re.sub(r"[\s*]", "", text.replace("−", "-").replace("×", "*")).lower()


def leaks_problem(passage: Passage, activity: Activity) -> bool:
    """Le passage contient-il l'exercice même de l'élève ? (le cours résout « 3x + 5 = 20 » en exemple : le
    montrer à l'élève qui fait E01 lui donnerait la solution). Le Retriever écarte déjà ces blocs un à un
    (`hide_problem_of`) ; ce contrôle final reste en dernier filet."""
    rel = (activity.math or {}).get("relation")
    return bool(rel) and _compact(rel) in _compact(passage.text)


def sources_for(retriever: Retriever, activity: Activity, misconception: str | None, competency: str | None,
                k: int = 1) -> list[dict[str, Any]]:
    """Passages du cours à montrer sous un indice : ceux de l'erreur type reconnue, sinon de la compétence."""
    retriever.hide_problem_of(activity)
    if misconception and misconception in retriever.pack.misconceptions:
        found = retriever.for_object("misconception", misconception, k=k + 2)
    elif competency and competency in retriever.pack.competencies:
        found = retriever.for_object("competency", competency, k=k + 2)
    else:
        return []
    return [p.as_dict() for p in found if not leaks_problem(p, activity)][:k]
