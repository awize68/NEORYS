"""Fournisseur LLM : modèle local servi par Ollama (Qwen par défaut).

  - URL : OLLAMA_BASE_URL (défaut http://localhost:11434 ; depuis le conteneur Docker,
    http://host.docker.internal:11434 pour joindre l'Ollama lancé sous Windows).
  - Modèle : OLLAMA_MODEL (défaut qwen3:4b, adapté à une inférence sur CPU), contexte OLLAMA_NUM_CTX (8192).
  - Sortie structurée : le schéma JSON du prompt est passé dans `format` ; Ollama contraint la
    génération. Si la réponse reste invalide, elle est réparée (voir `RepairingJsonProvider`).
  - Pas de réflexion (`think: false`) : plus rapide, et la sortie reste du JSON.
"""
from __future__ import annotations

from typing import Any

import httpx

from app.llm.provider import LlmUnavailable
from app.llm.repairing import RepairingJsonProvider, inline_refs  # noqa: F401  (inline_refs réexporté)


class OllamaProvider(RepairingJsonProvider):
    name = "ollama"
    label = "modèle local"
    small_model = True
    """Les modèles locaux reçoivent l'extraction découpée (par type d'élément et par morceau du document)."""

    def __init__(self, base_url: str = "http://localhost:11434", model: str = "qwen3:4b", num_ctx: int = 8192,
                 repairs: int = 2, timeout_s: float = 600.0, think: bool = False, temperature: float = 0.1,
                 client: httpx.Client | None = None):
        self.base_url, self.model, self.num_ctx = base_url.rstrip("/"), model, num_ctx
        self.repairs, self.think, self.temperature, self.timeout_s = repairs, think, temperature, timeout_s
        self.client = client or httpx.Client(timeout=httpx.Timeout(timeout_s, connect=10.0))

    def _chat(self, messages: list[dict[str, str]], schema: dict[str, Any]) -> tuple[str, bool]:
        body = {"model": self.model, "messages": messages, "format": schema, "stream": False, "think": self.think,
                "keep_alive": "15m", "options": {"temperature": self.temperature, "num_ctx": self.num_ctx}}
        try:
            r = self.client.post(f"{self.base_url}/api/chat", json=body)
        except httpx.TimeoutException as exc:
            raise LlmUnavailable(
                f"Ollama n'a pas répondu en {self.timeout_s:.0f} s ({self.model}) : augmentez LLM_TIMEOUT_SECONDS "
                "ou choisissez un modèle plus petit.") from exc
        except httpx.HTTPError as exc:
            raise LlmUnavailable(
                f"Ollama injoignable à {self.base_url} : lancez Ollama sur la machine "
                "(depuis Docker : OLLAMA_BASE_URL=http://host.docker.internal:11434).") from exc
        if r.status_code == 404:
            raise LlmUnavailable(f"Modèle « {self.model} » absent d'Ollama : exécutez `ollama pull {self.model}`.")
        if r.status_code >= 400:
            raise LlmUnavailable(f"Erreur Ollama ({r.status_code}) : {r.text[:300]}")
        data = r.json()
        return (data.get("message") or {}).get("content", ""), data.get("done_reason") == "length"
