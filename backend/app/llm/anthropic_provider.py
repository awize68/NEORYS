"""Fournisseur LLM : API Claude (Anthropic).

  - Clé : variable d'environnement ANTHROPIC_API_KEY (ou profil `ant auth login`), lue par le SDK.
    Elle n'est jamais écrite dans le dépôt ni dans la base.
  - Modèle par défaut : claude-opus-5-5 (NEORYS_ANTHROPIC_MODEL), réflexion adaptative,
    effort réglable (NEORYS_ANTHROPIC_EFFORT, `high` par défaut pour l'extraction).
  - Sortie structurée : le schéma Pydantic du prompt est transmis en `output_config.format` ;
    la réponse est de toute façon revalidée par `LlmService` (RG-T08).
  - Repli côté serveur en cas de refus (`fallbacks: "default"`) ; un refus final, une réponse
    tronquée ou une erreur d'API lèvent `LlmUnavailable` : rien n'est utilisé partiellement.
"""
from __future__ import annotations

import copy
import json
import time
from typing import Any

from app.llm.prompts import Prompt
from app.llm.provider import LlmProvider, LlmRawResult, LlmUnavailable

# Prix publics ($ par million de jetons, entrée / sortie), pour renseigner llm_call.cost.
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}

# Mots-clés JSON Schema que la sortie structurée n'impose pas : retirés du schéma envoyé,
# mais toujours vérifiés par la revalidation Pydantic.
_UNSUPPORTED = {"minLength", "maxLength", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
                "maxItems", "pattern", "default", "format"}


def strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Adapte un schéma Pydantic aux sorties structurées : objets fermés, toutes les clés requises."""
    out = copy.deepcopy(schema)

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for k in list(node):
                if k in _UNSUPPORTED:
                    del node[k]
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(out)
    return out


class ClaudeProvider(LlmProvider):
    name = "anthropic"

    def __init__(self, model: str = "claude-opus-5-5", effort: str = "high", max_tokens: int = 64000,
                 client: Any = None):
        self.model, self.effort, self.max_tokens = model, effort, max_tokens
        self._client = client

    def cache_identity(self) -> str:
        return f"anthropic|{self.model}|effort={self.effort}"

    @property
    def client(self):
        if self._client is None:
            import anthropic

            from app.config import get_settings

            # Clé de backend/.env (ANTHROPIC_API_KEY) ; sinon le SDK la cherche dans l'environnement.
            key = get_settings().anthropic_api_key or None
            self._client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        return self._client

    def complete_json(self, prompt: Prompt, variables: dict[str, Any], schema: dict[str, Any]) -> LlmRawResult:
        import anthropic

        t0 = time.perf_counter()
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": self.effort,
                              "format": {"type": "json_schema", "schema": strict_schema(schema)}},
            "messages": [{"role": "user", "content": prompt.render(variables)}],
            "betas": ["server-side-fallback-2026-07-01"],
            "fallbacks": "default",
        }
        if prompt.system:
            kwargs["system"] = prompt.system
        try:
            # Streaming : l'extraction d'un cours entier peut produire une longue réponse.
            with self.client.beta.messages.stream(**kwargs) as stream:
                msg = stream.get_final_message()
        except anthropic.AuthenticationError as exc:
            raise LlmUnavailable("Clé API Claude absente ou invalide (ANTHROPIC_API_KEY).") from exc
        except anthropic.RateLimitError as exc:
            raise LlmUnavailable("Limite de débit de l'API Claude atteinte ; réessayer plus tard.") from exc
        except anthropic.APIStatusError as exc:
            raise LlmUnavailable(f"Erreur de l'API Claude ({exc.status_code}) : {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise LlmUnavailable("API Claude injoignable (réseau).") from exc

        if msg.stop_reason == "refusal":
            raise LlmUnavailable("Le modèle a refusé la demande.")
        if msg.stop_reason == "max_tokens":
            raise LlmUnavailable("Réponse tronquée (limite de jetons atteinte).")
        text = next((b.text for b in msg.content if b.type == "text"), None)
        if text is None:
            raise LlmUnavailable("Réponse sans contenu texte.")
        try:
            output = json.loads(text)
        except json.JSONDecodeError as exc:
            raise LlmUnavailable("Réponse non JSON.") from exc
        return LlmRawResult(output=output, model=msg.model, latency_ms=int((time.perf_counter() - t0) * 1000),
                            cost=self._cost(msg))

    def _cost(self, msg) -> float | None:
        price = PRICES.get(self.model)
        usage = getattr(msg, "usage", None)
        if price is None or usage is None:
            return None
        tin = (usage.input_tokens or 0) + (getattr(usage, "cache_creation_input_tokens", 0) or 0)
        tin += (getattr(usage, "cache_read_input_tokens", 0) or 0) * 0.1
        return round((tin * price[0] + (usage.output_tokens or 0) * price[1]) / 1e6, 5)
