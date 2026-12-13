"""Fournisseur LLM générique : toute API « compatible OpenAI » (/chat/completions).

Utile quand l'inférence locale est trop lente : offres gratuites ou peu coûteuses (Groq, OpenRouter,
Mistral, Google AI Studio en mode OpenAI...), ou un serveur local (Ollama /v1, LM Studio, llama.cpp).

  - OPENAI_COMPAT_BASE_URL : URL de base, par ex. https://api.groq.com/openai/v1
  - OPENAI_COMPAT_API_KEY : clé (variable d'environnement uniquement, jamais dans le dépôt)
  - OPENAI_COMPAT_MODEL : identifiant du modèle chez ce fournisseur

Sortie structurée : `response_format` de type `json_schema` ; si le service le refuse, repli sur
`json_object` avec le schéma recopié dans la consigne. Réparation des sorties invalides comme pour Ollama.
"""
from __future__ import annotations

import json
from typing import Any

import httpx

from app.llm.provider import LlmUnavailable
from app.llm.repairing import ChatReply, RepairingJsonProvider


class OpenAICompatProvider(RepairingJsonProvider):
    name = "openai_compat"
    label = "modèle distant"
    small_model = False

    def __init__(self, base_url: str, api_key: str, model: str, repairs: int = 2, timeout_s: float = 600.0,
                 temperature: float = 0.1, small_model: bool = False, client: httpx.Client | None = None):
        if not base_url or not model:
            raise LookupError("Fournisseur openai_compat : définissez OPENAI_COMPAT_BASE_URL et OPENAI_COMPAT_MODEL.")
        self.base_url, self.api_key, self.model = base_url.rstrip("/"), api_key, model
        self.repairs, self.temperature, self.timeout_s, self.small_model = repairs, temperature, timeout_s, small_model
        self.json_schema_mode = True
        self.client = client or httpx.Client(timeout=httpx.Timeout(timeout_s, connect=10.0))

    def _post(self, body: dict[str, Any]) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        try:
            return self.client.post(f"{self.base_url}/chat/completions", json=body, headers=headers)
        except httpx.TimeoutException as exc:
            raise LlmUnavailable(f"Le service {self.base_url} n'a pas répondu en {self.timeout_s:.0f} s.") from exc
        except httpx.HTTPError as exc:
            raise LlmUnavailable(f"Service injoignable à {self.base_url} : {exc}") from exc

    def cache_identity(self) -> str:
        return f"openai_compat|{self.base_url}|{self.model}|t={self.temperature}"

    def _chat(self, messages: list[dict[str, str]], schema: dict[str, Any], max_tokens: int | None) -> ChatReply:
        body: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": self.temperature}
        if max_tokens:
            body["max_tokens"] = max_tokens
        if self.json_schema_mode:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "reponse", "schema": schema, "strict": False}}
            r = self._post(body)
            if (r.status_code in (400, 422) and "response_format" in r.text.lower()) or r.status_code == 501:
                self.json_schema_mode = False  # service sans json_schema : on retombe sur json_object
        if not self.json_schema_mode:
            msgs = [*messages[:-1], {"role": messages[-1]["role"], "content": messages[-1]["content"]
                                     + "\n\nSchéma JSON à respecter :\n" + json.dumps(schema, ensure_ascii=False)}]
            r = self._post({**body, "messages": msgs, "response_format": {"type": "json_object"}})
        if r.status_code in (401, 403):
            raise LlmUnavailable("Clé refusée par le service : vérifiez OPENAI_COMPAT_API_KEY.")
        if r.status_code == 404:
            raise LlmUnavailable(f"Modèle ou URL introuvable ({self.model} sur {self.base_url}).")
        if r.status_code == 429:
            raise LlmUnavailable("Quota du service atteint (429) : réessayez plus tard ou changez de modèle.")
        if r.status_code >= 400:
            raise LlmUnavailable(f"Erreur du service ({r.status_code}) : {r.text[:300]}")
        data = r.json()
        choice = (data.get("choices") or [{}])[0]
        usage = data.get("usage") or {}
        return ChatReply(text=(choice.get("message") or {}).get("content") or "",
                         truncated=choice.get("finish_reason") == "length",
                         tokens_in=int(usage.get("prompt_tokens") or 0),
                         tokens_out=int(usage.get("completion_tokens") or 0))
