"""Évaluation de l'extraction pédagogique (RG-M2-04) : rappel et précision par rapport à une vérité terrain.

Par défaut, la vérité terrain est le pack de référence (compétences C1 à C6, notions, prérequis,
erreurs types). Un fichier YAML peut la remplacer pour un autre document :

    competency: [C1, C2, C3, C4, C5, C6]
    concept: [K01, K02]
    prerequisite: [P1]
    misconception: [M01]

Deux lectures sont calculées :
  - « retenu » : le rapprochement réellement proposé à l'enseignant (code de l'IA, contrôlé, sinon lexical) ;
  - « lexical seul » : sans le code proposé par l'IA, pour mesurer ce que le modèle apporte.
"""
from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from app import models as m
from app.llm.provider import LlmProvider, LlmService
from app.packs.schema import Pack
from app.services.documents import parse_document
from app.services.extraction import KIND_TARGET, build_items, plan_extraction, resolve_match, run_plan

TABLES = ("competency", "concept", "prerequisite", "misconception")


def catalog_from_pack(pack: Pack) -> dict[str, dict[str, Any]]:
    """Même catalogue que `referential_catalog`, lu depuis les YAML du pack (pas de base nécessaire)."""
    cat: dict[str, dict[str, Any]] = {}
    for table, objs in (("competency", pack.competencies), ("concept", pack.concepts),
                        ("prerequisite", pack.prerequisites), ("misconception", pack.misconceptions)):
        for o in objs.values():
            desc = getattr(o, "description", None) or getattr(o, "definition", "") or ""
            cat[o.id] = {"table": table, "label": o.label, "description": desc, "id": None, "status": "proposed"}
    return cat


@dataclass
class TableScore:
    expected: list[str]
    found: list[str] = field(default_factory=list)
    found_lexical: list[str] = field(default_factory=list)
    elements: int = 0
    matched_elements: int = 0
    new_elements: list[str] = field(default_factory=list)

    @property
    def recall(self) -> float:
        return len(self.found) / len(self.expected) if self.expected else 1.0

    @property
    def recall_lexical(self) -> float:
        return len(self.found_lexical) / len(self.expected) if self.expected else 1.0

    @property
    def precision(self) -> float:
        return self.matched_elements / self.elements if self.elements else 1.0

    @property
    def missing(self) -> list[str]:
        return [c for c in self.expected if c not in self.found]


@dataclass
class EvalReport:
    document: str
    provider: str
    model: str
    elements: int
    sourced: int
    by_kind: dict[str, int]
    tables: dict[str, TableScore]
    usage: dict[str, Any] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)
    truncated: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"document": self.document, "provider": self.provider, "model": self.model, "usage": self.usage,
                "skipped": self.skipped, "truncated": self.truncated,
                "elements": self.elements, "sourced": self.sourced, "by_kind": self.by_kind,
                "tables": {t: {"expected": s.expected, "found": s.found, "missing": s.missing,
                               "recall": round(s.recall, 3), "recall_lexical_only": round(s.recall_lexical, 3),
                               "precision": round(s.precision, 3), "elements": s.elements,
                               "new_elements": s.new_elements} for t, s in self.tables.items()}}

    def render(self) -> str:
        kinds = ", ".join(f"{k} {v}" for k, v in sorted(self.by_kind.items()))
        lines = [f"Évaluation de l'extraction — {self.document}",
                 f"Fournisseur : {self.provider} · modèle : {self.model}",
                 f"Éléments proposés : {self.elements} ({kinds})",
                 f"Citations retrouvées dans le document : {self.sourced}/{self.elements}", "",
                 f"{'Objet':<15}{'Rappel':>10}{'Lexical seul':>14}{'Précision':>11}  Manquants / nouveaux"]
        for t, s in self.tables.items():
            lines.append(f"{t:<15}{s.recall:>9.0%} {s.recall_lexical:>13.0%} {s.precision:>10.0%}  "
                         f"manquants : {', '.join(s.missing) or 'aucun'}"
                         + (f" ; nouveaux : {'; '.join(s.new_elements)}" if s.new_elements else ""))
        for note in self.skipped:
            lines.append(f"APPEL SAUTÉ — {note}")
        for note in self.truncated:
            lines.append(f"Réponse coupée — {note}")
        return "\n".join(lines)


def load_truth(path: Path | None, pack: Pack) -> dict[str, list[str]]:
    if path is not None:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        return {t: list(data.get(t, [])) for t in TABLES}
    return {"competency": list(pack.competencies), "concept": list(pack.concepts),
            "prerequisite": list(pack.prerequisites), "misconception": list(pack.misconceptions)}


def evaluate_extraction(document: Path, pack: Pack, provider: LlmProvider,
                        truth: dict[str, list[str]] | None = None,
                        on_step: Callable[[int, int], None] | None = None) -> EvalReport:
    data = Path(document).read_bytes()
    parsed = parse_document(data, Path(document).suffix)
    chunks = [m.ResourceChunk(id=uuid.uuid4(), order=k, kind=c.kind, anchor=c.anchor, text=c.text)
              for k, c in enumerate(parsed)]
    catalog = catalog_from_pack(pack)
    level = (pack.manifest.level or {}).get("target", "")
    svc = LlmService(provider)
    plan = plan_extraction(provider, Path(document).stem, level, chunks, catalog, hashlib.sha256(data).hexdigest())
    result = run_plan(svc, plan, on_step)
    out = result.extraction
    items = build_items(out, chunks, catalog)
    truth = truth or load_truth(None, pack)

    tables = {t: TableScore(expected=truth.get(t, [])) for t in TABLES}
    for e, it in zip(out.elements, items, strict=True):
        target = KIND_TARGET.get(it.kind)
        if target is None:
            continue
        sc = tables[target.__tablename__]
        sc.elements += 1
        if it.match_code and it.match_code in sc.expected:
            sc.matched_elements += 1
            if it.match_code not in sc.found:
                sc.found.append(it.match_code)
        elif not it.match_code:
            sc.new_elements.append(it.label)
        lex, _, _ = resolve_match(it.kind, e.label, e.content, None, catalog)
        if lex and lex in sc.expected and lex not in sc.found_lexical:
            sc.found_lexical.append(lex)
    for sc in tables.values():
        sc.found.sort()
        sc.found_lexical.sort()
    by_kind: dict[str, int] = {}
    for it in items:
        by_kind[it.kind] = by_kind.get(it.kind, 0) + 1
    return EvalReport(document=Path(document).name, provider=provider.name, model=result.model or "?",
                      elements=len(items), sourced=sum(1 for i in items if i.sourced), by_kind=by_kind, tables=tables,
                      usage=dict(svc.usage), skipped=result.skipped, truncated=result.truncated)
