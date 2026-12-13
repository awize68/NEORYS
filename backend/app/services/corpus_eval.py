"""Évaluation de l'analyse des ressources sur le corpus de test (data/corpus, vérité terrain par document).

Deux étages, mesurés séparément :

1. **Lecture, sans IA** (F2.2) : le document est-il lu ? Les `passage` de la vérité terrain se
   retrouvent-ils dans les blocs ? Un passage absent des blocs ne pourra jamais être cité par l'IA.
   Ce niveau ne dépend d'aucun modèle : il est mesuré à chaque exécution.
2. **Extraction par l'IA** (F2.3 à F2.5), selon les mesures proposées dans data/corpus/README.md :
   rappel et précision (compétences, notions, prérequis, erreurs types), provenance, pièges,
   nouveaux objets. Ce niveau exige une réponse du modèle : API Claude, ou enregistrement rejoué.

Le découpage des évaluations en questions et le rattachement question -> compétences relèvent du
module 6 et ne sont pas mesurés ici.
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
from app.llm.provider import LlmOutputInvalid, LlmProvider, LlmService, LlmUnavailable
from app.packs.yaml_source import read_and_validate
from app.services.documents import DocumentUnreadable, locate_quote, parse_document
from app.services.extraction import KIND_TARGET, build_items, plan_extraction, run_plan, similarity
from app.services.extraction_eval import catalog_from_pack

TABLES = ("competency", "concept", "prerequisite", "misconception")
TRUTH_KEYS = {  # table -> (obligatoires, optionnels, nouveaux)
    "competency": ("competences", None, None),
    "concept": ("notions", "notions_optionnelles", "notions_nouvelles"),
    "prerequisite": ("prerequis", "prerequis_optionnels", None),
    "misconception": ("erreurs_types", "erreurs_types_optionnelles", "erreurs_types_nouvelles"),
}
TABLE_FR = {"competency": "Compétences", "concept": "Notions", "prerequisite": "Prérequis",
            "misconception": "Erreurs types"}


# --------------------------------------------------------------------------- référentiel du document
def catalog_for(ref: str, repo_root: Path) -> tuple[dict[str, dict[str, Any]], str]:
    path = repo_root / ref
    if path.suffix in (".yaml", ".yml"):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        cat: dict[str, dict[str, Any]] = {}
        for table, key in (("competency", "competencies"), ("concept", "concepts"),
                           ("prerequisite", "prerequisites"), ("misconception", "misconceptions")):
            for o in data.get(key, []) or []:
                desc = o.get("description") or o.get("definition") or ""
                cat[o["id"]] = {"table": table, "label": o["label"], "description": desc, "id": None,
                                "status": "proposed"}
        return cat, (data.get("level") or {}).get("target", "")
    pack = read_and_validate(path)
    return catalog_from_pack(pack), (pack.manifest.level or {}).get("target", "")


def _refs(entries) -> list[str]:
    out = []
    for e in entries or []:
        out.append(e["ref"] if isinstance(e, dict) else str(e))
    return out


# --------------------------------------------------------------------------- résultats
@dataclass
class TableResult:
    required: list[str]
    optional: list[str]
    found: list[str] = field(default_factory=list)
    good_source: list[str] = field(default_factory=list)
    proposed: int = 0
    correct: int = 0
    wrong: list[str] = field(default_factory=list)

    @property
    def recall(self) -> float | None:
        return len(self.found) / len(self.required) if self.required else None

    @property
    def precision(self) -> float | None:
        return self.correct / self.proposed if self.proposed else None


@dataclass
class DocResult:
    document: str
    readable_expected: bool
    readable: bool
    reading_error: str | None = None
    blocks: int = 0
    passages: int = 0
    passages_found: int = 0
    missing_passages: list[str] = field(default_factory=list)
    extraction: str = "non lancée"
    """ok | non mesurée : <raison> | échec : <raison> | sans objet"""
    model: str | None = None
    skipped_calls: int = 0
    usage: dict[str, Any] = field(default_factory=dict)
    elements: int = 0
    tables: dict[str, TableResult] = field(default_factory=dict)
    new_expected: list[dict[str, Any]] = field(default_factory=list)
    traps: list[str] = field(default_factory=list)
    traps_hit: list[str] = field(default_factory=list)

    @property
    def reading_ok(self) -> bool:
        if not self.readable_expected:
            return not self.readable  # un scan doit échouer, proprement
        return self.readable and self.passages_found == self.passages

    def provenance(self) -> float | None:
        found = sum(len(t.found) for t in self.tables.values())
        good = sum(len(t.good_source) for t in self.tables.values())
        return good / found if found else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "document": self.document, "lecture": {
                "attendue": self.readable_expected, "lu": self.readable, "erreur": self.reading_error,
                "blocs": self.blocks, "passages": self.passages, "passages_retrouves": self.passages_found,
                "passages_manquants": self.missing_passages, "ok": self.reading_ok},
            "extraction": {
                "etat": self.extraction, "modele": self.model, "elements": self.elements,
                "provenance": self.provenance(),
                "tables": {t: {"obligatoires": r.required, "retrouves": r.found, "rappel": r.recall,
                               "precision": r.precision, "proposes": r.proposed, "erreurs": r.wrong}
                           for t, r in self.tables.items()},
                "nouveaux_attendus": self.new_expected, "pieges_crees": self.traps_hit}}


# --------------------------------------------------------------------------- évaluation
def _passages(node) -> list[str]:
    out: list[str] = []
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "passage" and isinstance(v, str):
                out.append(v)
            else:
                out.extend(_passages(v))
    elif isinstance(node, list):
        for v in node:
            out.extend(_passages(v))
    return out


def _contains(hay: str | None, needle: str) -> bool:
    return bool(hay) and locate_quote(needle, hay) is not None


def evaluate_document(truth_path: Path, doc_path: Path, provider: LlmProvider | None,
                      repo_root: Path, on_step: Callable[[int, int], None] | None = None) -> DocResult:
    truth = yaml.safe_load(truth_path.read_text(encoding="utf-8"))
    meta, expected = truth["document"], truth.get("attendu") or {}
    res = DocResult(document=doc_path.name, readable_expected=meta.get("texte_extractible", True), readable=False)
    data = doc_path.read_bytes()
    try:
        parsed = parse_document(data, doc_path.suffix)
    except DocumentUnreadable as exc:
        res.reading_error = str(exc)
        res.extraction = "sans objet"
        return res
    res.readable, res.blocks = True, len(parsed)
    passages = list(dict.fromkeys(_passages(expected)))
    res.passages = len(passages)
    res.missing_passages = [p for p in passages if not any(locate_quote(p, c.text) for c in parsed)]
    res.passages_found = res.passages - len(res.missing_passages)
    if not res.readable_expected or provider is None:
        res.extraction = "sans objet" if not res.readable_expected else "non lancée"
        return res

    catalog, level = catalog_for(meta["referentiel"], repo_root)
    chunks = [m.ResourceChunk(id=uuid.uuid4(), order=k, kind=c.kind, anchor=c.anchor, text=c.text)
              for k, c in enumerate(parsed)]
    by_id = {c.id: c for c in chunks}
    svc = LlmService(provider)
    res.usage = svc.usage  # même objet : rempli au fil des appels, y compris en cas d'échec
    try:
        plan = plan_extraction(provider, doc_path.stem, level, chunks, catalog, hashlib.sha256(data).hexdigest())
        result = run_plan(svc, plan, on_step)
        out = result.extraction
    except LlmUnavailable as exc:
        res.extraction = "non mesurée : " + (
            "aucun enregistrement à rejouer" if "enregistrement" in str(exc) else str(exc))
        return res
    except LlmOutputInvalid as exc:
        res.extraction = f"échec : {exc}"
        return res
    res.extraction, res.model = "ok", result.model
    res.skipped_calls = len(result.skipped)
    items = build_items(out, chunks, catalog)
    res.elements = len(items)

    # vérité terrain par table
    passage_of: dict[str, str] = {}
    for table, (req_key, opt_key, _new) in TRUTH_KEYS.items():
        req = _refs(expected.get(req_key))
        opt = _refs(expected.get(opt_key)) if opt_key else []
        if table == "competency":  # les compétences des objectifs sont acceptées sans être exigées
            opt += [c for o in expected.get("objectifs", []) or [] for c in o.get("competences", [])]
        for e in expected.get(req_key) or []:
            if isinstance(e, dict) and e.get("passage"):
                passage_of.setdefault(e["ref"], e["passage"])
        res.tables[table] = TableResult(required=req, optional=sorted(set(opt) - set(req)))
    news = []
    for table, (_r, _o, new_key) in TRUTH_KEYS.items():
        for n in (expected.get(new_key) or []) if new_key else []:
            news.append({"table": table, "libelle": n["libelle"], "passage": n.get("passage"), "propose": False})

    for it in items:
        target = KIND_TARGET.get(it.kind)
        if target is None:
            continue
        table = target.__tablename__
        tr = res.tables[table]
        tr.proposed += 1
        chunk_text = by_id[it.source_chunk_id].text if it.source_chunk_id else None
        if it.match_code and it.match_code in tr.required + tr.optional:
            tr.correct += 1
            if it.match_code in tr.required and it.match_code not in tr.found:
                tr.found.append(it.match_code)
            exp_passage = passage_of.get(it.match_code)
            if exp_passage and it.match_code not in tr.good_source and (
                    _contains(chunk_text, exp_passage) or _contains(exp_passage, it.source_quote or "")):
                tr.good_source.append(it.match_code)
            continue
        if not it.match_code:
            hit = next((n for n in news if n["table"] == table and (
                (n["passage"] and _contains(chunk_text, n["passage"]))
                or similarity(it.label, n["libelle"]) >= 0.5)), None)
            if hit is not None:
                hit["propose"] = True
                tr.correct += 1
                continue
        tr.wrong.append(f"{it.label} -> {it.match_code or 'nouvel objet'}")
    for tr in res.tables.values():
        tr.found.sort()
        tr.good_source.sort()
    res.new_expected = news

    res.traps = [t["texte"] for t in truth.get("ne_doit_pas_etre_extrait") or []]
    for trap in res.traps:
        for it in items:
            if it.kind in ("example", "exercise", "method"):
                continue  # un piège porte sur les objets du référentiel (compétences, notions...)
            if any(_contains(x, trap) for x in (it.label, it.content, it.source_quote)):
                res.traps_hit.append(f"{trap} (extrait comme {it.kind} « {it.label} »)")
                break
    return res


def corpus_documents(corpus_dir: Path) -> list[tuple[Path, Path]]:
    out = []
    for t in sorted(corpus_dir.glob("*/verite-terrain/*.yaml")):
        truth = yaml.safe_load(t.read_text(encoding="utf-8"))
        files = truth["document"]["fichier"]
        for f in files if isinstance(files, list) else [files]:
            out.append((t, t.parent.parent / "documents" / f))
    return out


def evaluate_corpus(corpus_dir: Path, provider: LlmProvider | None, repo_root: Path,
                    progress: Callable[[str, int, int], None] | None = None) -> list[DocResult]:
    out = []
    for t, d in corpus_documents(corpus_dir):
        step = (lambda k, n, name=d.name: progress(name, k, n)) if progress else None
        out.append(evaluate_document(t, d, provider, repo_root, step))
    return out


# --------------------------------------------------------------------------- rendu
def _pct(v: float | None) -> str:
    return "—" if v is None else f"{v:.0%}"


def render(results: list[DocResult]) -> str:
    lines = ["Étage 1 — lecture des documents, sans IA", "",
             f"{'Document':<40}{'Blocs':>6}{'Passages':>11}  Résultat"]
    for r in results:
        if not r.readable:
            verdict = ("échec attendu, message clair" if not r.readable_expected else "ÉCHEC") + f" : {r.reading_error}"
            lines.append(f"{r.document:<40}{'—':>6}{'—':>11}  {verdict}")
        else:
            verdict = "ok" if r.reading_ok else (
                "lu alors qu'un échec était attendu" if not r.readable_expected
                else f"passages introuvables : {'; '.join(r.missing_passages[:3])}")
            lines.append(f"{r.document:<40}{r.blocks:>6}{f'{r.passages_found}/{r.passages}':>11}  {verdict}")
    ok = sum(r.reading_ok for r in results)
    lines += ["", f"Lecture conforme : {ok}/{len(results)} documents.", "",
              "Étage 2 — extraction par l'IA (mesures de data/corpus/README.md)", ""]
    measured = [r for r in results if r.extraction == "ok"]
    for r in results:
        if r.extraction not in ("ok", "sans objet"):
            lines.append(f"{r.document:<40}{r.extraction}")
    if not measured:
        lines.append("Aucune extraction mesurée : lancer avec --provider ollama (modèle local), openai_compat "
                     "ou anthropic.")
        return "\n".join(lines)
    lines.append(f"{'Document':<40}" + "".join(f"{TABLE_FR[t][:12]:>16}" for t in TABLES)
                 + f"{'Provenance':>12}{'Pièges':>8}{'Nouveaux':>10}")
    for r in measured:
        cells = "".join(f"{_pct(r.tables[t].recall) + ' / ' + _pct(r.tables[t].precision):>16}" for t in TABLES)
        news = f"{sum(n['propose'] for n in r.new_expected)}/{len(r.new_expected)}" if r.new_expected else "—"
        lines.append(f"{r.document:<40}{cells}{_pct(r.provenance()):>12}{len(r.traps_hit):>8}{news:>10}")
    lines.append("(rappel / précision par type d'objet)")
    for t in TABLES:
        rec = [r.tables[t].recall for r in measured if r.tables[t].recall is not None]
        pre = [r.tables[t].precision for r in measured if r.tables[t].precision is not None]
        lines.append(f"Moyenne {TABLE_FR[t].lower():<14} rappel {_pct(sum(rec) / len(rec) if rec else None):>5}"
                     f"   précision {_pct(sum(pre) / len(pre) if pre else None):>5}")
    hits = [h for r in measured for h in r.traps_hit]
    lines.append(f"Pièges créés à tort : {len(hits)}" + (f" ({'; '.join(hits)})" if hits else ""))
    return "\n".join(lines)
