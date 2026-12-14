"""Mesure de la recherche dans le cours (RAG), sans base : `python -m app.cli eval-retrieval`.

Vérité terrain tirée du pack lui-même : pour chaque erreur type et chaque compétence, les sections du cours
atteintes en suivant les liens du référentiel (notions et fiches méthodes → `course.md#ancre`).

On mesure la recherche par SIMILARITÉ SEULE (sans ces liens) : c'est elle qui sert pour une ressource dont les
éléments n'ont pas encore de lien validé, et pour une question libre. Rappel@k : une section attendue est
parmi les k premières. Compare un modèle de plongement à un autre (lexical, bge-m3…) sur la même base.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from app.ai.embeddings import Embedder, cosine
from app.ai.retrieval import linked_refs, object_query
from app.packs.loader import split_markdown
from app.packs.schema import Pack
from app.services.indexing import passage_text


@dataclass
class Case:
    kind: str
    code: str
    expected: set[str]
    ranked: list[str]

    def rank(self) -> int | None:
        return next((i + 1 for i, a in enumerate(self.ranked) if a in self.expected), None)


@dataclass
class RetrievalReport:
    model: str
    k: int
    passages: int
    cases: list[Case] = field(default_factory=list)
    seconds: float = 0.0

    def recall(self, kind: str | None = None) -> float:
        cs = [c for c in self.cases if kind is None or c.kind == kind]
        return sum(1 for c in cs if (c.rank() or 99) <= self.k) / len(cs) if cs else 0.0

    def mrr(self) -> float:
        return sum(1 / r for c in self.cases if (r := c.rank())) / len(self.cases) if self.cases else 0.0

    def render(self) -> str:
        lines = [f"Recherche par similarité — modèle {self.model}, {self.passages} passages, "
                 f"{len(self.cases)} requêtes, {self.seconds:.1f} s",
                 f"  rappel@{self.k} : {self.recall():.0%} (erreurs types {self.recall('misconception'):.0%}, "
                 f"compétences {self.recall('competency'):.0%}) ; MRR {self.mrr():.2f}", ""]
        for c in self.cases:
            r = c.rank()
            mark = "✓" if (r or 99) <= self.k else "✗"
            lines.append(f"  {mark} {c.code:<4} rang {r or '-':<2} attendu {', '.join(sorted(c.expected))} ; "
                         f"trouvé {', '.join(c.ranked[:self.k])}")
        return "\n".join(lines)


def evaluate_retrieval(pack: Pack, embedder: Embedder, k: int = 3) -> RetrievalReport:
    t0 = time.perf_counter()
    title, passages = "", []
    for kind, anchor, text in split_markdown(pack.course_markdown or ""):
        if kind == "heading":
            title = text
        else:
            passages.append((anchor or "", passage_text(title, text)))
    vectors = embedder.embed([t for _, t in passages])
    report = RetrievalReport(embedder.model_id, k, len(passages))
    for kind, codes in (("misconception", pack.misconceptions), ("competency", pack.competencies)):
        for code in codes:
            expected = {a for (doc, a) in linked_refs(pack, kind, code) if doc == "course.md"}
            if not expected:
                continue
            q = embedder.embed([object_query(pack, kind, code)])[0]
            best: dict[str, float] = {}
            for (anchor, _), v in zip(passages, vectors, strict=True):
                best[anchor] = max(best.get(anchor, -1.0), cosine(q, v))
            ranked = [a for a, _ in sorted(best.items(), key=lambda kv: -kv[1])]
            report.cases.append(Case(kind, code, expected, ranked))
    report.seconds = time.perf_counter() - t0
    return report
