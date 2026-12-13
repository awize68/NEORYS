"""Fournisseur LLM : modèle local servi par Ollama (Qwen par défaut).

  - URL : OLLAMA_BASE_URL (défaut http://localhost:11434 ; depuis le conteneur Docker,
    http://host.docker.internal:11434 pour joindre l'Ollama lancé sous Windows).
  - Modèle : OLLAMA_MODEL (défaut qwen3.5:9b ; qwen3:4b sur une machine modeste), contexte OLLAMA_NUM_CTX (8192).
  - Sortie structurée : le schéma JSON du prompt est passé dans `format` ; Ollama contraint la
    génération. Si la réponse reste invalide, elle est réparée (voir `RepairingJsonProvider`).
  - Pas de réflexion (`think: false`) : plus rapide, et la sortie reste du JSON.
  - Point d'appel OLLAMA_ENDPOINT : `generate` (défaut) ou `chat`. Avec la famille Qwen 3.5 et la
    réflexion désactivée, plusieurs versions d'Ollama ignorent le schéma `format` sur /api/chat
    alors qu'elles le respectent sur /api/generate (ollama/ollama#14645, corrigé vers la 0.31.2).
    En mode `generate`, la conversation (consigne, réponse fautive, demande de correction) est
    mise à plat dans un seul prompt.
"""
from __future__ import annotations

from typing import Any

import httpx

from app.llm.provider import LlmUnavailable
from app.llm.repairing import ChatReply, RepairingJsonProvider, inline_refs  # noqa: F401  (inline_refs réexporté)


class OllamaProvider(RepairingJsonProvider):
    name = "ollama"
    label = "modèle local"
    small_model = True
    """Les modèles locaux reçoivent l'extraction découpée (par type d'élément et par morceau du document)."""

    def __init__(self, base_url: str = "http://localhost:11434", model: str = "qwen3.5:9b", num_ctx: int = 8192,
                 repairs: int = 2, timeout_s: float = 600.0, think: bool = False, temperature: float = 0.1,
                 endpoint: str = "generate", num_predict: int = 0, client: httpx.Client | None = None):
        if endpoint not in ("generate", "chat"):
            raise LookupError(f"OLLAMA_ENDPOINT inconnu : {endpoint} (generate ou chat)")
        self.endpoint, self.num_predict = endpoint, num_predict
        self.base_url, self.model, self.num_ctx = base_url.rstrip("/"), model, num_ctx
        self.repairs, self.think, self.temperature, self.timeout_s = repairs, think, temperature, timeout_s
        self.client = client or httpx.Client(timeout=httpx.Timeout(timeout_s, connect=10.0))

    def cache_identity(self) -> str:
        return f"ollama|{self.model}|ctx={self.num_ctx}|think={self.think}|t={self.temperature}|{self.endpoint}"

    def _chat(self, messages: list[dict[str, str]], schema: dict[str, Any], max_tokens: int | None) -> ChatReply:
        options: dict[str, Any] = {"temperature": self.temperature, "num_ctx": self.num_ctx}
        # plafond de réponse : OLLAMA_NUM_PREDICT s'il est fixé, sinon celui du prompt (coupe une boucle)
        if self.num_predict or max_tokens:
            options["num_predict"] = self.num_predict or max_tokens
        # num_ctx reste FIXE d'un appel à l'autre : le changer forcerait Ollama à recharger le modèle.
        common = {"model": self.model, "format": schema, "stream": False, "think": self.think, "keep_alive": "30m",
                  "options": options}
        if self.endpoint == "chat":
            url, body = f"{self.base_url}/api/chat", {**common, "messages": messages}
        else:
            url, body = f"{self.base_url}/api/generate", {**common, **flatten(messages)}
        try:
            r = self.client.post(url, json=body)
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
        if self.endpoint == "generate":
            text, thinking = data.get("response", ""), data.get("thinking") or ""
        else:
            msg = data.get("message") or {}
            text, thinking = msg.get("content", ""), msg.get("thinking") or ""
        return ChatReply(text=text or "", truncated=data.get("done_reason") == "length",
                         tokens_in=int(data.get("prompt_eval_count") or 0), tokens_out=int(data.get("eval_count") or 0),
                         thinking_chars=len(thinking))


def flatten(messages: list[dict[str, str]]) -> dict[str, str]:
    """Conversation -> `system` + `prompt` pour /api/generate (le modèle applique son propre gabarit)."""
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    turns = [m for m in messages if m["role"] != "system"]
    if len(turns) == 1:
        prompt = turns[0]["content"]
    else:
        parts = [turns[0]["content"]]
        for m in turns[1:]:
            label = "Ta réponse précédente" if m["role"] == "assistant" else "Correction demandée"
            parts.append(f"--- {label} ---\n{m['content']}")
        prompt = "\n\n".join(parts)
    return {"system": system, "prompt": prompt} if system else {"prompt": prompt}
