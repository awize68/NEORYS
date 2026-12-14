"""Plongements (embeddings) des passages de cours, pour la recherche « RAG ».

Même principe que l'accès au LLM (D10) : une interface, plusieurs implémentations, un repli sans modèle.

  - `OllamaEmbedder` : bge-m3 servi par le MÊME Ollama que le LLM (OLLAMA_BASE_URL), point d'appel
    /api/embed. Vecteurs de dimension 1024 = colonne `resource_chunk.embedding`. Un plongement ne génère
    pas de texte : il coûte une fraction de seconde sur CPU, là où un appel à qwen coûte des minutes.
  - `LexicalEmbedder` : sac de mots haché, sans modèle ni réseau. Tests, CI, démo hors ligne. Qualité
    moindre, mais même interface et même dimension.

Chaque vecteur est stocké avec l'identifiant du modèle qui l'a produit (`embedding_model`) : on ne compare
jamais un vecteur bge-m3 à un vecteur lexical.
"""
from __future__ import annotations

import math
import re
import time
import unicodedata
import zlib
from abc import ABC, abstractmethod
from functools import lru_cache

import httpx

from app.models.referential import EMBEDDING_DIM


class EmbeddingUnavailable(Exception):
    """Le modèle de plongement n'a pas répondu (Ollama arrêté, modèle absent, délai dépassé)."""


class Embedder(ABC):
    model_id: str
    """Identifiant stocké avec chaque vecteur (ex. « ollama:bge-m3 »)."""

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]:
        """Un vecteur de dimension EMBEDDING_DIM par texte, dans le même ordre."""

    def embed_query(self, text: str) -> list[float]:
        return _cached_query(self, text)


@lru_cache(maxsize=512)
def _cached_query(embedder: Embedder, text: str) -> list[float]:
    # Les requêtes du tuteur sont construites à partir du référentiel (libellé d'une erreur type…) :
    # elles reviennent souvent, on ne les recalcule pas.
    return embedder.embed([text])[0]


class OllamaEmbedder(Embedder):
    def __init__(self, base_url: str = "http://localhost:11434", model: str = "bge-m3", timeout_s: float = 120.0,
                 batch: int = 16, client: httpx.Client | None = None):
        self.base_url, self.model, self.batch = base_url.rstrip("/"), model, max(1, batch)
        self.model_id = f"ollama:{model}"
        self.timeout_s = timeout_s
        self._down_until = 0.0
        self.client = client or httpx.Client(timeout=httpx.Timeout(timeout_s, connect=10.0))

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch):
            out.extend(self._call(texts[i:i + self.batch]))
        return out

    RETRY_AFTER_S = 300.0
    """Après une panne, on ne réessaie pas avant 5 min : un indice ne doit pas attendre un Ollama éteint."""

    def _call(self, texts: list[str]) -> list[list[float]]:
        if time.monotonic() < self._down_until:
            raise EmbeddingUnavailable(f"Ollama indisponible récemment ({self.base_url}) : nouvel essai plus tard.")
        try:
            return self._post(texts)
        except EmbeddingUnavailable:
            self._down_until = time.monotonic() + self.RETRY_AFTER_S
            raise

    def _post(self, texts: list[str]) -> list[list[float]]:
        try:
            r = self.client.post(f"{self.base_url}/api/embed",
                                 json={"model": self.model, "input": texts, "keep_alive": "30m"})
        except httpx.TimeoutException as exc:
            raise EmbeddingUnavailable(f"Ollama n'a pas répondu en {self.timeout_s:.0f} s ({self.model}).") from exc
        except httpx.HTTPError as exc:
            raise EmbeddingUnavailable(f"Ollama injoignable à {self.base_url} : {exc}") from exc
        if r.status_code == 404:
            raise EmbeddingUnavailable(f"Modèle {self.model} absent d'Ollama : lancez `ollama pull {self.model}`.")
        if r.status_code >= 400:
            raise EmbeddingUnavailable(f"Ollama a refusé le plongement ({r.status_code}) : {r.text[:200]}")
        vectors = r.json().get("embeddings") or []
        if len(vectors) != len(texts) or any(len(v) != EMBEDDING_DIM for v in vectors):
            dims = {len(v) for v in vectors}
            raise EmbeddingUnavailable(
                f"{self.model} renvoie {len(vectors)} vecteur(s) de dimension {dims or '?'} ; attendu "
                f"{len(texts)} de dimension {EMBEDDING_DIM} (bge-m3).")
        return vectors

    def __hash__(self) -> int:  # pour le cache des requêtes
        return hash(self.model_id)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, OllamaEmbedder) and other.model_id == self.model_id


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


STOPWORDS = frozenset("""les des une est dans pour que qui par sur avec pas plus son ses aux ces cette mais
ou donc car tout tous elle ils nous vous leur leurs sont etre avoir fait faire quand comme""".split())


class LexicalEmbedder(Embedder):
    """Repli sans modèle : chaque mot (accents retirés, tronqué à 6 lettres, une racine grossière qui
    rapproche « transposer » et « transposé ») incrémente une case du vecteur. Déterministe."""

    model_id = "lexical:v1"

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            v = [0.0] * EMBEDDING_DIM
            for w in re.findall(r"[a-z]{3,}", _fold(t)):
                if w not in STOPWORDS:
                    v[zlib.crc32(w[:6].encode()) % EMBEDDING_DIM] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out

    def __hash__(self) -> int:
        return hash(self.model_id)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, LexicalEmbedder)


def cosine(a: list[float], b: list[float]) -> float:
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b, strict=True)) / (na * nb) if na and nb else 0.0


def get_embedder(name: str | None = None, model: str | None = None) -> Embedder:
    """Modèle de plongement configuré : EMBED_PROVIDER (`ollama` ou `lexical`), EMBED_MODEL (bge-m3)."""
    from app.config import get_settings

    s = get_settings()
    name = (name or s.embed_provider).strip().lower()
    if name == "lexical":
        return LexicalEmbedder()
    if name == "ollama":
        return OllamaEmbedder(s.ollama_base_url, model or s.embed_model, s.embed_timeout_seconds, s.embed_batch)
    raise LookupError(f"Modèle de plongement inconnu : {name} (ollama ou lexical)")
