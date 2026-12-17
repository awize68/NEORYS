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
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app import models as m
from app.i18n.detect import detect_language
from app.llm.prompts import PROMPTS, Prompt

T = TypeVar("T", bound=BaseModel)


@dataclass
class LlmRawResult:
    output: dict[str, Any]
    model: str
    latency_ms: int = 0
    cost: float | None = None
    usage: dict[str, int] | None = None
    """Jetons envoyés / reçus (tous essais compris), si le fournisseur les donne."""
    cached: bool = False


class LlmProvider(ABC):
    name: str
    small_model: bool = False
    """Vrai pour un modèle local : l'extraction lui est servie en tâches plus petites."""

    def cache_identity(self) -> str | None:
        """Ce qui détermine la réponse en plus du prompt (fournisseur, modèle, réglages). None : pas de cache."""
        return None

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

    def __init__(self, message: str, usage: dict[str, int] | None = None):
        super().__init__(message)
        self.usage = usage or {}


# --------------------------------------------------------------------------- enregistrements
CONTENT_VARIABLES = ("chunks", "passages", "hint", "reference_explanation", "statement", "target_label",
                     "target_description", "title")
"""Variables qui portent le texte du cours : leur langue est celle dans laquelle l'IA doit répondre."""
LANGUAGE_DIRECTIVE = {
    "en": "Le cours est rédigé en anglais : rédige TOUS les textes de ta réponse en anglais (libellés, contenus, "
          "explications, questions, options) ; recopie les citations exactement, sans les traduire.",
    "ar": "Le cours est rédigé en arabe : rédige TOUS les textes de ta réponse en arabe standard moderne, simple "
          "et adapté aux élèves (libellés, contenus, explications, questions, options) ; garde les expressions "
          "mathématiques telles quelles (x, =, chiffres) ; recopie les citations exactement, sans les traduire.",
}


def content_language(variables: dict[str, Any]) -> str:
    """Langue du cours fourni au prompt (`_lang` imposé par l'appelant, sinon détectée sur le texte)."""
    if variables.get("_lang"):
        return str(variables["_lang"])[:2]
    text = " ".join(str(variables[k]) for k in CONTENT_VARIABLES if isinstance(variables.get(k), str))
    return detect_language(text)


def in_content_language(prompt: Prompt, variables: dict[str, Any]) -> Prompt:
    """Les consignes sont écrites en français (langue source) ; si le cours est dans une autre langue, l'IA est
    tenue d'y répondre. Rien ne change pour un cours en français (mêmes empreintes de cache)."""
    directive = LANGUAGE_DIRECTIVE.get(content_language(variables))
    if directive is None:
        return prompt
    return replace(prompt, system=f"{prompt.system or ''}\n{directive}".strip())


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

    def cache_identity(self) -> str | None:
        return self.inner.cache_identity()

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
    def __init__(self, provider: LlmProvider, db: Session | None = None, *, cache_dir: Path | None = None,
                 use_cache: bool | None = None):
        from app.config import get_settings

        s = get_settings()
        self.provider, self.db = provider, db
        self.last_model: str | None = None
        self.last_truncated = False
        """Vrai si la dernière réponse était coupée et n'a été que partiellement récupérée."""
        self.use_cache = s.llm_cache if use_cache is None else use_cache
        self.cache_dir = Path(cache_dir or s.llm_cache_dir)
        self.usage = {"calls": 0, "cache_hits": 0, "model_calls": 0, "attempts": 0, "tokens_in": 0, "tokens_out": 0,
                      "thinking_chars": 0, "seconds": 0.0}
        """Cumul sur la vie du service : appels, réponses servies par le cache, jetons envoyés et reçus."""

    # ----------------------------------------------------------------------- cache des réponses
    def _cache_path(self, prompt: Prompt, variables: dict[str, Any], schema: dict[str, Any]) -> Path | None:
        """Empreinte : identité du modèle (nom, réglages) + prompt (id, version, système) + texte envoyé + schéma.
        Le texte envoyé contient les blocs du morceau : un même morceau, même dans un autre fichier, est retrouvé."""
        identity = self.provider.cache_identity() if self.use_cache else None
        if not identity:
            return None
        key = json.dumps([identity, prompt.id, prompt.version, prompt.system, prompt.render(variables), schema],
                         ensure_ascii=False, sort_keys=True)
        digest = hashlib.sha256(key.encode()).hexdigest()
        return self.cache_dir / digest[:2] / f"{digest}.json"

    def run(self, prompt_id: str, variables: dict[str, Any]) -> tuple[BaseModel, m.LlmCall | None]:
        """Exécute un prompt. Toute réponse est journalisée ; seule une réponse conforme est renvoyée."""
        prompt = in_content_language(PROMPTS[prompt_id], variables)
        schema = prompt.output_model.model_json_schema()
        payload = json.dumps({"prompt": prompt.id, "v": prompt.version, "vars": variables}, sort_keys=True, default=str)
        input_hash = hashlib.sha256(payload.encode()).hexdigest()
        t0 = time.perf_counter()
        error, parsed, raw, unavailable = None, None, None, False
        self.usage["calls"] += 1
        cache_path = self._cache_path(prompt, variables, schema)
        if cache_path is not None and cache_path.exists():
            try:
                hit = json.loads(cache_path.read_text(encoding="utf-8"))
                parsed = prompt.output_model.model_validate(hit["output"])
                raw = LlmRawResult(output=hit["output"], model=hit["model"], latency_ms=0, cost=0.0, cached=True)
                self.usage["cache_hits"] += 1
            except (ValueError, KeyError, ValidationError):
                parsed, raw = None, None  # entrée de cache illisible : on rappelle le modèle
        if raw is None:
            self.usage["model_calls"] += 1
            try:
                raw = self.provider.complete_json(prompt, variables, schema)
                parsed = prompt.output_model.model_validate(raw.output)
            except ValidationError as exc:
                error = f"sortie non conforme au schéma : {exc.error_count()} erreur(s)"
            except LlmOutputRejected as exc:
                error = str(exc)
                for k in ("attempts", "tokens_in", "tokens_out", "thinking_chars"):
                    self.usage[k] += int(exc.usage.get(k, 0))
            except LlmUnavailable as exc:
                error, unavailable = str(exc), True
            if raw is not None and raw.usage:
                for k in ("attempts", "tokens_in", "tokens_out", "thinking_chars"):
                    self.usage[k] += int(raw.usage.get(k, 0))
            if parsed is not None and cache_path is not None:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_text(json.dumps({"prompt_id": prompt.id, "prompt_version": prompt.version,
                                                  "model": raw.model, "output": raw.output}, ensure_ascii=False),
                                      encoding="utf-8")
        self.usage["seconds"] += time.perf_counter() - t0
        self.last_truncated = bool(raw and raw.usage and raw.usage.get("truncated"))
        self.last_model = raw.model if raw else None
        latency = raw.latency_ms if raw and raw.latency_ms else int((time.perf_counter() - t0) * 1000)
        call = None
        if self.db is not None:
            logged_model = (f"cache:{raw.model}" if raw.cached else raw.model)[:100] if raw else "?"
            call = m.LlmCall(provider=self.provider.name, model=logged_model, prompt_id=prompt.id,
                             prompt_version=prompt.version, input_hash=input_hash,
                             output=raw.output if raw else None, schema_valid=parsed is not None,
                             error=error,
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
                                  endpoint=s.ollama_endpoint, num_predict=s.ollama_num_predict)
        return RecordingProvider(provider, s.llm_recordings_dir) if record else provider
    if name == "openai_compat":
        from app.llm.openai_compat_provider import OpenAICompatProvider

        provider = OpenAICompatProvider(base_url=s.openai_compat_base_url, api_key=s.openai_compat_api_key,
                                        model=model or s.openai_compat_model, repairs=s.llm_repairs,
                                        timeout_s=s.llm_timeout_seconds)
        return RecordingProvider(provider, s.llm_recordings_dir) if record else provider
    raise LookupError(f"Fournisseur LLM inconnu ou non configuré : {name}")
