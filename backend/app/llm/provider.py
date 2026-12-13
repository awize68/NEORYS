"""Accès au LLM derrière une interface unique (décision D10).

  - `LlmProvider` : interface abstraite. Un fournisseur commercial ou un modèle local
    l'implémentent ; le reste de l'application ne connaît que `LlmService`.
  - Sorties STRUCTURÉES : chaque prompt déclare un schéma Pydantic ; une sortie invalide est
    rejetée (et journalisée), jamais utilisée telle quelle.
  - Prompts VERSIONNÉS (app/llm/prompts.py) ; chaque appel est journalisé dans `llm_call`
    pour la provenance des objets « proposés par l'IA ».
  - `OfflineProvider` : aucun appel réseau. Réponses enregistrées (data/llm_recordings/) ou
    construites à partir du catalogue validé du pack. Mode par défaut du PoC, plan B de la démo (A10)
    et fournisseur des tests.
  - `ClaudeProvider` (app/llm/anthropic_provider.py) : API Claude, clé dans ANTHROPIC_API_KEY.
  - `RecordingProvider` : enveloppe un fournisseur réel et enregistre ses sorties, pour les rejouer
    ensuite hors ligne (démo sans clé, tests de référence).

Le LLM n'intervient JAMAIS dans la correction : il explique, extrait, propose.
"""
from __future__ import annotations

import hashlib
import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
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
    small_model: bool = False
    """Vrai pour un modèle local : l'extraction lui est servie en tâches plus petites."""

    @abstractmethod
    def complete_json(self, prompt: Prompt, variables: dict[str, Any], schema: dict[str, Any]) -> LlmRawResult:
        """Renvoie un objet JSON censé respecter `schema` (il sera revalidé par l'appelant).

        Lève `LlmUnavailable` si le fournisseur ne peut pas répondre (réseau, quota, refus, absence
        d'enregistrement) : l'appel est alors journalisé en échec et rien n'est utilisé.
        """


class LlmUnavailable(Exception):
    """Le fournisseur n'a pas produit de réponse exploitable."""


class LlmOutputInvalid(Exception):
    """La réponse ne respecte pas le schéma attendu : elle est rejetée en bloc (RG-T08)."""


class LlmOutputRejected(LlmUnavailable):
    """Levée par un fournisseur dont la sortie reste invalide après réparation ; `LlmService` la
    traduit en `LlmOutputInvalid` (le modèle a répondu, mais rien d'utilisable)."""


# --------------------------------------------------------------------------- enregistrements
def replay_key(prompt: Prompt, variables: dict[str, Any]) -> str | None:
    """Clé d'enregistrement : `_replay_key` fourni par l'appelant (ex. l'empreinte du document)."""
    key = variables.get("_replay_key")
    return f"{prompt.id}-v{prompt.version}-{key}" if key else None


def read_recording(recordings_dir: Path | None, prompt: Prompt, variables: dict[str, Any]) -> dict | None:
    key = replay_key(prompt, variables)
    if recordings_dir is None or key is None:
        return None
    f = Path(recordings_dir) / f"{key}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


class OfflineProvider(LlmProvider):
    """Fournisseur hors ligne : déterministe, sans réseau.

    1. un enregistrement existe pour (prompt, version, `_replay_key`) : il est rejoué ;
    2. sinon le prompt fournit un repli hors ligne (ex. texte validé du catalogue) ;
    3. sinon `LlmUnavailable`.
    """

    name = "offline"

    def __init__(self, recordings_dir: Path | None = None):
        self.recordings_dir = recordings_dir

    def complete_json(self, prompt: Prompt, variables: dict[str, Any], schema: dict[str, Any]) -> LlmRawResult:
        rec = read_recording(self.recordings_dir, prompt, variables)
        if rec is not None:
            return LlmRawResult(output=rec["output"], model=f"replay:{rec.get('model', '?')}")
        if prompt.offline is None:
            raise LlmUnavailable(
                f"Aucune réponse hors ligne pour le prompt {prompt.id} v{prompt.version}"
                + (f" (enregistrement {replay_key(prompt, variables)} absent)" if replay_key(prompt, variables) else "")
                + ". Configurez un fournisseur réel (NEORYS_LLM_PROVIDER=anthropic).")
        return LlmRawResult(output=prompt.offline(variables), model="offline-replay")


class RecordingProvider(LlmProvider):
    """Appelle `inner` et enregistre chaque sortie valide JSON, pour la rejouer avec `OfflineProvider`."""

    def __init__(self, inner: LlmProvider, recordings_dir: Path):
        self.inner, self.recordings_dir = inner, Path(recordings_dir)
        self.name, self.small_model = inner.name, inner.small_model

    def complete_json(self, prompt: Prompt, variables: dict[str, Any], schema: dict[str, Any]) -> LlmRawResult:
        raw = self.inner.complete_json(prompt, variables, schema)
        key = replay_key(prompt, variables)
        if key:
            self.recordings_dir.mkdir(parents=True, exist_ok=True)
            (self.recordings_dir / f"{key}.json").write_text(json.dumps({
                "prompt_id": prompt.id, "prompt_version": prompt.version, "provider": self.inner.name,
                "model": raw.model, "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "output": raw.output}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return raw


class LlmService:
    def __init__(self, provider: LlmProvider, db: Session | None = None):
        self.provider, self.db = provider, db
        self.last_model: str | None = None

    def run(self, prompt_id: str, variables: dict[str, Any]) -> tuple[BaseModel, m.LlmCall | None]:
        """Exécute un prompt. Toute réponse est journalisée ; seule une réponse conforme est renvoyée."""
        prompt = PROMPTS[prompt_id]
        schema = prompt.output_model.model_json_schema()
        payload = json.dumps({"prompt": prompt.id, "v": prompt.version, "vars": variables}, sort_keys=True, default=str)
        input_hash = hashlib.sha256(payload.encode()).hexdigest()
        t0 = time.perf_counter()
        error, parsed, raw, unavailable = None, None, None, False
        try:
            raw = self.provider.complete_json(prompt, variables, schema)
            parsed = prompt.output_model.model_validate(raw.output)
        except ValidationError as exc:
            error = f"sortie non conforme au schéma : {exc.error_count()} erreur(s)"
        except LlmOutputRejected as exc:
            error = str(exc)
        except LlmUnavailable as exc:
            error, unavailable = str(exc), True
        self.last_model = raw.model if raw else None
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
            raise (LlmUnavailable if unavailable else LlmOutputInvalid)(error)
        return parsed, call


def get_provider(name: str | None = None, *, record: bool = False, model: str | None = None) -> LlmProvider:
    """Fournisseur configuré : `offline`/`replay` (défaut, sans réseau), `ollama` (modèle local),
    `openai_compat` (API compatible OpenAI) ou `anthropic` (API Claude)."""
    from app.config import get_settings

    s = get_settings()
    name = (name or s.llm_provider).strip().lower()
    if name in ("offline", "replay"):
        return OfflineProvider(s.llm_recordings_dir)
    if name == "anthropic":
        from app.llm.anthropic_provider import ClaudeProvider

        provider: LlmProvider = ClaudeProvider(model=model or s.anthropic_model, effort=s.anthropic_effort)
        return RecordingProvider(provider, s.llm_recordings_dir) if record else provider
    if name == "ollama":
        from app.llm.ollama_provider import OllamaProvider

        provider = OllamaProvider(base_url=s.ollama_base_url, model=model or s.ollama_model, num_ctx=s.ollama_num_ctx,
                                  repairs=s.llm_repairs, timeout_s=s.llm_timeout_seconds, think=s.ollama_think,
                                  endpoint=s.ollama_endpoint)
        return RecordingProvider(provider, s.llm_recordings_dir) if record else provider
    if name == "openai_compat":
        from app.llm.openai_compat_provider import OpenAICompatProvider

        provider = OpenAICompatProvider(base_url=s.openai_compat_base_url, api_key=s.openai_compat_api_key,
                                        model=model or s.openai_compat_model, repairs=s.llm_repairs,
                                        timeout_s=s.llm_timeout_seconds)
        return RecordingProvider(provider, s.llm_recordings_dir) if record else provider
    raise LookupError(f"Fournisseur LLM inconnu ou non configuré : {name}")
