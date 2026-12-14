"""Routeur d'intentions : la question libre d'un élève → une intention d'une liste FERMÉE.

Ordre : règles (gratuites, explicables) → similarité de plongements avec des phrases d'exemple (bge-m3, une
fraction de seconde) → « bloqué » par défaut (le tuteur donne alors l'indice suivant : c'est sans risque).
Le LLM génératif n'est pas appelé : trop lent pour un clic, et une liste fermée n'en a pas besoin.
Le texte de l'élève n'est pas conservé (données de mineurs) : seule l'intention reconnue est journalisée.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum

from app.ai.embeddings import Embedder, EmbeddingUnavailable, cosine


class Intent(StrEnum):
    POURQUOI_FAUX = "pourquoi_faux"
    BLOQUE = "bloque"
    DEMANDE_SOLUTION = "demande_solution"
    DEFINITION = "definition"
    EXERCICE_SUIVANT = "exercice_suivant"
    VERIFIER = "verifier"
    HORS_SUJET = "hors_sujet"


EXAMPLES: dict[Intent, list[str]] = {
    Intent.POURQUOI_FAUX: ["pourquoi c'est faux", "je comprends pas mon erreur", "où est mon erreur",
                           "qu'est-ce qui ne va pas dans mon calcul", "pourquoi ma ligne est rouge"],
    Intent.BLOQUE: ["je sais pas quoi faire", "je suis bloqué", "comment je commence", "aide moi",
                    "je comprends rien à l'exercice", "et après je fais quoi"],
    Intent.DEMANDE_SOLUTION: ["donne moi la réponse", "c'est quoi le résultat", "dis moi la solution",
                              "tu peux le faire à ma place", "corrige moi l'exercice"],
    Intent.DEFINITION: ["c'est quoi un coefficient", "que veut dire inconnue", "c'est quoi un membre",
                        "ça veut dire quoi inéquation", "c'est quoi une solution"],
    Intent.EXERCICE_SUIVANT: ["exercice suivant", "j'ai fini je fais quoi maintenant", "donne moi un autre exercice",
                              "je veux m'entraîner encore"],
    Intent.VERIFIER: ["est-ce que c'est juste", "j'ai bon", "vérifie ma réponse", "c'est correct"],
    Intent.HORS_SUJET: ["tu aimes le foot", "quelle heure est-il", "raconte une blague", "t'es qui"],
}

RULES: list[tuple[str, Intent]] = [
    (r"\b(donne|dis|montre|ecris)\b.*\b(reponse|solution|resultat|correction)\b|\ba ma place\b",
     Intent.DEMANDE_SOLUTION),
    (r"\b(c'?est quoi|qu'?est-ce qu'?une?|veut dire|signifie|definition)\b", Intent.DEFINITION),
    (r"\bpourquoi\b|\bfaux\b|\berreur\b|\btromp", Intent.POURQUOI_FAUX),
    (r"\b(suivant|autre exercice|j'?ai fini|encore un)\b", Intent.EXERCICE_SUIVANT),
    (r"\b(j'?ai bon|est (juste|bon|correct)|verifie)\b", Intent.VERIFIER),
    (r"\bbloqu|\bcommencer?\b|\bsais pas\b|\baide\b|\bcomprends? (pas|rien)\b", Intent.BLOQUE),
]
THRESHOLD = {"lexical:v1": 0.45}
DEFAULT_THRESHOLD = 0.6
"""Similarité minimale pour accepter l'intention la plus proche (bge-m3 ; à mesurer sur de vraies questions)."""


def fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", t.replace("’", "'")).strip()


@dataclass
class Routed:
    intent: Intent
    method: str
    """règle | plongement | défaut"""
    score: float | None = None


def route(message: str | None, embedder: Embedder | None) -> Routed:
    if not message or not message.strip():
        return Routed(Intent.BLOQUE, "défaut")
    text = fold(message)
    for pattern, intent in RULES:
        if re.search(pattern, text):
            return Routed(intent, "règle")
    if embedder is not None:
        try:
            q = embedder.embed_query(text)
            best = max(((cosine(q, embedder.embed_query(fold(ex))), intent)
                        for intent, exs in EXAMPLES.items() for ex in exs), key=lambda x: x[0])
            if best[0] >= THRESHOLD.get(embedder.model_id, DEFAULT_THRESHOLD):
                return Routed(best[1], "plongement", round(best[0], 3))
        except EmbeddingUnavailable:
            pass
    return Routed(Intent.BLOQUE, "défaut")
