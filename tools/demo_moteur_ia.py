"""Démo : comment les briques IA de NEORYS s'articulent (docs/09-architecture-ia.md).

    python tools/demo_moteur_ia.py                       # hors ligne, sans modèle (plongements lexicaux)
    python tools/demo_moteur_ia.py --embed ollama        # vrais plongements bge-m3 via Ollama
    python tools/demo_moteur_ia.py --embed ollama --llm ollama   # + reformulation par qwen3.5:9b

Un élève écrit une ligne fausse puis pose une question libre. L'orchestrateur (agent BORNÉ) :
  1. classe la question parmi des intentions FERMÉES (règles, puis plongements : 0 appel LLM) ;
  2. fait vérifier la réponse par SymPy (vérité) ;
  3. choisit l'indice par les règles du pack (échelle d'indices) ;
  4. cherche le passage du cours validé qui en parle (RAG) ;
  5. fait éventuellement reformuler par le LLM, sous garde-fous ;
  6. propose l'exercice suivant (recommandation déterministe et expliquée).
Ce fichier est un prototype de démonstration : il ne touche pas à la base.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import unicodedata
import urllib.request
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.hints import next_hint, rephrasing_is_safe  # noqa: E402
from app.core.tutor import topo_rank  # noqa: E402
from app.domain_engines import Response, get_engine  # noqa: E402
from app.packs.loader import split_markdown  # noqa: E402
from app.packs.schema import Pack  # noqa: E402
from app.packs.yaml_source import read_and_validate  # noqa: E402

PACK_DIR = ROOT / "data/packs/maths-equations-inequations-1"


# =========================================================================== 1. Plongements (bge-m3)
class Embedder(Protocol):
    model_id: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class OllamaEmbedder:
    """bge-m3 servi par Ollama : POST /api/embed. Rapide sur CPU (pas de génération de texte)."""

    def __init__(self, base_url: str = "http://localhost:11434", model: str = "bge-m3"):
        self.base_url, self.model_id = base_url.rstrip("/"), model

    def embed(self, texts: list[str]) -> list[list[float]]:
        req = urllib.request.Request(f"{self.base_url}/api/embed", method="POST",
                                     data=json.dumps({"model": self.model_id, "input": texts}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.loads(r.read())["embeddings"]


def _norm(t: str) -> str:
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()


class LexicalEmbedder:
    """Repli sans modèle (tests, CI) : sac de mots haché. Même interface, qualité moindre."""

    model_id, dim = "lexical-hash", 512

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for w in re.findall(r"[a-z]{3,}", _norm(t)):
                v[zlib.crc32(w[:6].encode()) % self.dim] += 1.0  # racine grossière : « transposer » ~ « transposé »
            out.append(v)
        return out


def cosine(a: list[float], b: list[float]) -> float:
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b, strict=True)) / (na * nb) if na and nb else 0.0


# =========================================================================== 2. RAG : passages validés
@dataclass
class Passage:
    anchor: str
    title: str
    text: str
    score: float = 0.0


class CourseRetriever:
    """Index des passages du cours VALIDÉ. En production : ResourceChunk.embedding (pgvector, 1024 dim.),
    filtré sur les ressources validées du cours, et liens ReferentialSource consultés d'abord."""

    def __init__(self, pack: Pack, embedder: Embedder):
        self.embedder, self.passages = embedder, []
        title = anchor = ""
        for kind, anc, text in split_markdown(pack.course_markdown or ""):
            if kind == "heading":
                title, anchor = text, anc or ""
            elif len(text) > 40:  # un passage = un bloc, avec le titre de sa section en contexte
                self.passages.append(Passage(anchor, re.sub(r"\s*\{#.*\}", "", title), text))
        self.vectors = embedder.embed([f"{p.title}\n{p.text}" for p in self.passages])

    def search(self, query: str, k: int = 2) -> list[Passage]:
        q = self.embedder.embed([query])[0]
        pairs = zip(self.passages, self.vectors, strict=True)
        scored = [Passage(p.anchor, p.title, p.text, cosine(q, v)) for p, v in pairs]
        return sorted(scored, key=lambda p: -p.score)[:k]


# =========================================================================== 3. Routeur d'intentions (fermé)
INTENTS = {
    "demande_solution": ["donne moi la réponse", "c'est quoi le résultat", "dis moi la solution"],
    "pourquoi_faux": ["pourquoi c'est faux", "je comprends pas mon erreur", "où est mon erreur"],
    "definition": ["c'est quoi un coefficient", "que veut dire inconnue", "c'est quoi un membre"],
    "bloque": ["je sais pas quoi faire", "je suis bloqué", "comment je commence"],
}
RULES = [(r"\b(r[eé]ponse|solution|r[eé]sultat)\b.*\b(donne|dis)|\b(donne|dis)\b.*\b(r[eé]ponse|solution)",
          "demande_solution"),
         (r"pourquoi|faux|erreur|trompe", "pourquoi_faux"),
         (r"c'?est quoi|veut dire|d[eé]finition", "definition"),
         (r"bloqu|commence|sais pas", "bloque")]


def route(message: str, embedder: Embedder) -> tuple[str, str]:
    """Règles d'abord (gratuites), plongements ensuite. Le LLM n'est PAS appelé : la liste est fermée."""
    for pattern, intent in RULES:
        if re.search(pattern, message.lower()):
            return intent, "règle"
    q = embedder.embed([message])[0]
    best = max(((cosine(q, v), name) for name, ex in INTENTS.items() for v in embedder.embed(ex)))
    return (best[1], f"plongement {best[0]:.2f}") if best[0] > 0.5 else ("bloque", "défaut")


# =========================================================================== 4. Recommandation
@dataclass
class Reco:
    activity: str
    competency: str
    rationale: str


def recommend_next(pack: Pack, mastery: dict[str, str], done: set[str]) -> Reco | None:
    """Couche « progression » (aucun diagnostic actif) : compétence la plus en amont non maîtrisée dont
    les compétences requises sont au moins en cours ; difficulté adaptée à l'état. Déterministe, expliqué.
    La couche « remédiation » existe déjà : app/core/tutor.recommend (diagnostics → catalogue)."""
    rank = topo_rank(pack)
    ok = {"in_progress", "mastered"}
    target = {"not_observed": 1, "fragile": 1, "in_progress": 2}
    for c in sorted(pack.competencies, key=lambda c: (rank[c], c)):
        state = mastery.get(c, "not_observed")
        if state == "mastered" or not all(mastery.get(r) in ok for r in pack.competencies[c].requires):
            continue
        cands = [a for a in pack.activities.values() if a.id not in done and a.role in ("practice", "discriminating")
                 and any(k.id == c and k.role == "main" for k in a.competencies)]
        cands.sort(key=lambda a: (abs((a.difficulty or 1) - target[state]), a.id))
        if cands:
            a = cands[0]
            req = ", ".join(pack.competencies[c].requires) or "aucun"
            return Reco(a.id, c, f"{c} est « {state} » et ses prérequis ({req}) sont acquis ou en cours : "
                                 f"exercice {a.id}, difficulté {a.difficulty} (cible {target[state]}), non fait.")
    return None


# =========================================================================== 5. Rédaction (LLM, optionnelle)
def rephrase(text: str, statement: str, llm: str | None) -> tuple[str, str]:
    if not llm:
        return text, "pack (aucun LLM)"
    from app.llm.provider import LlmService, get_provider  # même porte d'entrée que le reste (RG-T08)
    out, _ = LlmService(get_provider(llm)).run("rephrase_hint", {"hint": text, "statement": statement,
                                                                 "level": "3e"})
    return (out.text, f"LLM {llm}") if rephrasing_is_safe(text, out.text) else (text, "pack (reformulation refusée)")


# =========================================================================== 6. Orchestrateur (agent borné)
@dataclass
class Turn:
    activity: str
    steps: list[str]
    message: str
    hints_seen: dict[str, int] = field(default_factory=dict)


@dataclass
class Reply:
    text: str
    sources: list[Passage]
    next: Reco | None
    trace: list[str]


class TutorAgent:
    """Les « outils » sont les briques ci-dessus. Le plan de chaque intention est FIXÉ dans le code :
    le LLM ne choisit ni l'outil, ni l'action, ni la justesse (cahier des charges : pas d'agent autonome)."""

    def __init__(self, pack: Pack, embedder: Embedder, llm: str | None = None):
        self.pack, self.embedder, self.llm = pack, embedder, llm
        self.engine = get_engine(pack.manifest.domain_engine.id)
        self.rag = CourseRetriever(pack, embedder)

    def handle(self, t: Turn, mastery: dict[str, str], done: set[str]) -> Reply:
        trace: list[str] = []
        act = self.pack.activities[t.activity]
        intent, how = route(t.message, self.embedder)
        trace.append(f"route        → {intent} ({how})")

        analysis = self.engine.analyze(act, Response(steps=t.steps), self.pack.misconceptions)
        trace.append(f"sympy        → rupture ligne {analysis.rupture_line}, erreur type {analysis.misconception}")

        if intent == "definition":
            hint_text, focus = "Voici ce que dit ton cours :", None
        else:  # pourquoi_faux, bloque, demande_solution : jamais la solution, toujours l'indice suivant
            hint = next_hint(self.pack, self.engine, act, Response(steps=t.steps), t.hints_seen)
            hint_text, focus = hint.text, hint.misconception
            trace.append(f"indice       → niveau {hint.level} ({hint.kind}) de l'échelle {hint.ladder}")
            if intent == "demande_solution":
                hint_text = "Je ne donne pas la solution, mais je t'aide à la trouver. " + hint_text

        if focus:  # requête construite par le CODE à partir du diagnostic, pas par l'élève
            mc = self.pack.misconceptions[focus]
            query = f"{mc.label}. {mc.description} {mc.likely_cause}"
        else:
            query = t.message
        sources = self.rag.search(query)
        trace.append("rag          → " + ", ".join(f"§{p.title[:28]} ({p.score:.2f})" for p in sources))

        text, who = rephrase(hint_text, act.statement, self.llm)
        trace.append(f"rédaction    → {who}")

        nxt = recommend_next(self.pack, mastery, done)
        trace.append(f"recommandation → {nxt.activity if nxt else 'aucune'}")
        return Reply(text, sources, nxt, trace)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--embed", choices=["lexical", "ollama"], default="lexical")
    ap.add_argument("--llm", choices=["ollama", "openai_compat"], default=None)
    ap.add_argument("--ollama-url", default="http://localhost:11434")
    a = ap.parse_args()
    pack = read_and_validate(PACK_DIR)
    emb: Embedder = OllamaEmbedder(a.ollama_url) if a.embed == "ollama" else LexicalEmbedder()
    agent = TutorAgent(pack, emb, a.llm)
    mastery = {"C1": "mastered", "C2": "fragile", "C3": "in_progress"}
    turns = [
        Turn("E01", ["3x = 20 + 5"], "pourquoi c'est faux ?"),
        Turn("E01", ["3x = 20 + 5"], "donne moi la réponse stp", hints_seen={"H-M01": 1}),
        Turn("E01", [], "c'est quoi le coefficient de x"),
    ]
    for t in turns:
        r = agent.handle(t, mastery, done={"E01"})
        print(f"\n=== Élève sur {t.activity} : {t.steps or '(rien écrit)'} — « {t.message} »")
        for line in r.trace:
            print("   ", line)
        print(f"  Tuteur : {r.text}")
        for p in r.sources[:1]:
            print(f"  Source : cours, § {p.title} — « {p.text[:110].strip()}… »")
        if r.next:
            print(f"  Ensuite : {r.next.activity}. Pourquoi : {r.next.rationale}")


if __name__ == "__main__":
    main()
