"""Accès au LLM derrière une interface unique (décision D10).

  - `LlmProvider` : interface abstraite. Un fournisseur commercial ou un modèle local
    l'implémentent ; le reste de l'application ne connaît que `LlmService`.
  - Sorties STRUCTURÉES : chaque prompt déclare un schéma Pydantic ; une sortie invalide est
    rejetée (et journalisée), jamais utilisée telle quelle.
  - Prompts VERSIONNÉS (app/llm/prompts.py) ; chaque appel est journalisé dans `llm_call`
    pour la provenance des objets « proposés par l'IA ».
  - `OfflineProvider` : aucun appel réseau. Réponses pré-enregistrées ou construites à partir
    du catalogue validé du pack. C'est le mode par défaut du PoC et le plan B de la démo (A10).

Le LLM n'intervient JAMAIS dans la correction : il explique, extrait, propose.
"""
from __future__ import annotations

import hashlib
import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app import models as m
from app.llm.prompts import PROMPTS, Prompt

T = TypeVar("T", bound=BaseModel)


@dataclass
class LlmRawResult:
    output: dict[str, Any]
    model: str
    latency_ms: int = 0
    cost: float | None = None


class LlmProvider(ABC):
    name: str

    @abstractmethod
    def complete_json(self, prompt: Prompt, variables: dict[str, Any], schema: dict[str, Any]) -> LlmRawResult:
        """Renvoie un objet JSON censé respecter `schema` (il sera revalidé par l'appelant)."""


class OfflineProvider(LlmProvider):
    """Fournisseur hors ligne : déterministe, sans réseau. Chaque prompt fournit son repli."""

    name = "offline"

    def complete_json(self, prompt: Prompt, variables: dict[str, Any], schema: dict[str, Any]) -> LlmRawResult:
        if prompt.offline is None:
            raise NotImplementedError(f"Pas de réponse hors ligne pour le prompt {prompt.id}")
        return LlmRawResult(output=prompt.offline(variables), model="offline-replay")


class LlmOutputInvalid(Exception):
    pass


class LlmService:
    def __init__(self, provider: LlmProvider, db: Session | None = None):
        self.provider, self.db = provider, db

    def run(self, prompt_id: str, variables: dict[str, Any]) -> tuple[BaseModel, m.LlmCall | None]:
        prompt = PROMPTS[prompt_id]
        schema = prompt.output_model.model_json_schema()
        payload = json.dumps({"prompt": prompt.id, "v": prompt.version, "vars": variables}, sort_keys=True, default=str)
        input_hash = hashlib.sha256(payload.encode()).hexdigest()
        t0 = time.perf_counter()
        error, parsed, raw = None, None, None
        try:
            raw = self.provider.complete_json(prompt, variables, schema)
            parsed = prompt.output_model.model_validate(raw.output)
        except ValidationError as exc:
            error = f"sortie non conforme au schéma : {exc.error_count()} erreur(s)"
        latency = raw.latency_ms if raw and raw.latency_ms else int((time.perf_counter() - t0) * 1000)
        call = None
        if self.db is not None:
            call = m.LlmCall(provider=self.provider.name, model=raw.model if raw else "?", prompt_id=prompt.id,
                             prompt_version=prompt.version, input_hash=input_hash,
                             output=raw.output if raw else None, schema_valid=parsed is not None, error=error,
                             latency_ms=latency, cost=raw.cost if raw else None)
            self.db.add(call)
            self.db.flush()
        if parsed is None:
            raise LlmOutputInvalid(error)
        return parsed, call


def get_provider(name: str) -> LlmProvider:
    if name == "offline":
        return OfflineProvider()
    # Brancher ici un fournisseur réel (API commerciale ou modèle local) implémentant LlmProvider.
    raise LookupError(f"Fournisseur LLM inconnu ou non configuré : {name}")
