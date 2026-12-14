"""Orchestrateur du tuteur : un agent BORNÉ.

Il reçoit la question libre d'un élève sur son exercice, reconnaît l'intention (app/agent/router.py), puis
exécute un PLAN FIXÉ dans le code (table `PLANS`) avec des outils qui sont les briques déjà en place :

  hint    : SymPy + échelle d'indices + passages du cours (RAG) ; trace enregistrée comme un indice demandé ;
  check   : vérification ligne par ligne (sans la solution) ;
  define  : passage du cours qui définit la notion demandée (RAG) ;
  next    : exercice suivant conseillé (recommandation).

Le LLM ne choisit ni l'outil, ni l'action, ni la justesse d'une réponse : le cahier des charges exclut l'« agent
autonome multi-outils » (§1.2). Chaque étape est tracée (outil, résumé, durée) pour le panneau de l'enseignant.
Aucun appel au LLM génératif sur ce chemin : la reformulation reste un bouton, servi d'abord depuis les
reformulations validées.
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

from app.agent.router import Intent, Routed, fold, route
from app.ai.embeddings import Embedder
from app.ai.retrieval import Retriever, leaks_problem
from app.packs.schema import Activity, Pack

PLANS: dict[Intent, list[str]] = {
    Intent.POURQUOI_FAUX: ["hint"],
    Intent.BLOQUE: ["hint"],
    Intent.DEMANDE_SOLUTION: ["hint"],  # jamais la solution : l'indice suivant de l'échelle
    Intent.VERIFIER: ["check"],
    Intent.DEFINITION: ["define"],
    Intent.EXERCICE_SUIVANT: ["next"],
    Intent.HORS_SUJET: [],
}
PREFIX = {
    Intent.DEMANDE_SOLUTION: "Je ne donne pas la solution, mais je t'aide à la trouver. ",
}
OFF_TOPIC = ("Je suis là pour t'aider sur ton exercice de maths. Dis-moi ce qui te bloque, ou demande un indice.")


@dataclass
class ToolCall:
    tool: str
    summary: str
    ms: int


@dataclass
class TutorReply:
    intent: str
    method: str
    text: str
    hint: dict[str, Any] | None = None
    sources: list[dict[str, Any]] = field(default_factory=list)
    next: dict[str, Any] | None = None
    trace: list[ToolCall] = field(default_factory=list)

    def as_dict(self, with_trace: bool) -> dict[str, Any]:
        d = asdict(self)
        if not with_trace:
            d.pop("trace")
        return d


@dataclass
class Tools:
    """Outils branchés par l'API : chacun fait une chose et renvoie des données, jamais du texte libre de LLM."""

    hint: Callable[[dict[str, Any]], dict[str, Any]]
    """Reçoit la trace de l'agent, renvoie l'indice (comme POST /api/tutor/hints)."""
    check: Callable[[], dict[str, Any]]
    next: Callable[[], dict[str, Any]]
    retriever: Retriever | None


def define(retriever: Retriever | None, pack: Pack, activity: Activity, message: str) -> list[dict[str, Any]]:
    """Notion nommée dans la question (libellé d'une notion du pack) → son passage ; sinon similarité."""
    if retriever is None:
        return []
    retriever.hide_problem_of(activity)
    words = set(re.findall(r"[a-z]{4,}", fold(message)))

    def matched(label: str) -> int:
        return sum(1 for w in re.findall(r"[a-z]{4,}", fold(label)) if w in words or w.rstrip("s") in words)

    best = max(pack.concepts.values(), key=lambda k: (matched(k.label), -len(k.label)), default=None)
    if best is not None and matched(best.label):
        found = retriever.for_object("concept", best.id, k=1, fill=False)
        keys = [w for w in re.findall(r"[a-z]{4,}", fold(best.label)) if w in words or w.rstrip("s") in words]
        for p in found:  # dans la section, les blocs qui nomment la notion
            blocks = [b for b in p.text.split("\n\n") if any(k.rstrip("s") in fold(b) for k in keys)]
            p.text = "\n\n".join(blocks[:2]) or p.text
    else:
        found = retriever.search(message, k=1)
    return [p.as_dict() for p in found if not leaks_problem(p, activity)]


class TutorAgent:
    def __init__(self, pack: Pack, activity: Activity, embedder: Embedder | None, tools: Tools):
        self.pack, self.activity, self.embedder, self.tools = pack, activity, embedder, tools

    def handle(self, message: str | None) -> TutorReply:
        trace: list[ToolCall] = []

        def run(tool: str, fn: Callable[[], Any], summary: Callable[[Any], str]) -> Any:
            t0 = time.perf_counter()
            out = fn()
            trace.append(ToolCall(tool, summary(out), int((time.perf_counter() - t0) * 1000)))
            return out

        routed: Routed = run("route", lambda: route(message, self.embedder),
                             lambda r: f"{r.intent} ({r.method}{f', {r.score}' if r.score else ''})")
        reply = TutorReply(routed.intent.value, routed.method, "")
        for step in PLANS[routed.intent]:
            if step == "hint":
                agent_trace = {"intent": routed.intent.value, "method": routed.method}
                h = run("hint", lambda t=agent_trace: self.tools.hint(t),
                        lambda h: f"niveau {h['level']} ({h['kind']}) de l'échelle {h.get('ladder') or '-'} ; "
                                  f"{len(h['details'].get('sources') or [])} passage(s) du cours")
                reply.hint, reply.sources = h, h["details"].get("sources") or []
                reply.text = PREFIX.get(routed.intent, "") + h["text"]
            elif step == "check":
                c = run("check", self.tools.check, lambda c: c.get("situation", ""))
                reply.text = c.get("message") or "Écris tes lignes : je vérifie chacune d'elles."
            elif step == "define":
                src = run("define", lambda: define(self.tools.retriever, self.pack, self.activity, message or ""),
                          lambda s: ", ".join(f"§ {p['title']} ({p['found_by']})" for p in s) or "aucun passage")
                reply.sources = src
                reply.text = ("Voici ce que dit ton cours :" if src else
                              "Je n'ai pas trouvé ce passage dans ton cours : demande à ton professeur.")
            elif step == "next":
                n = run("next", self.tools.next, lambda n: f"{n.get('kind')} → {n.get('activity') or '-'}")
                reply.next = n
                reply.text = (f"Je te conseille « {n.get('title') or n['activity']} ». {n['why']}"
                              if n.get("activity") else n["why"])
        if not reply.text:
            reply.text = OFF_TOPIC
        reply.trace = trace
        return reply
