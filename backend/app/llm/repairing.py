"""Base commune aux fournisseurs « ouverts » (Ollama, API compatibles OpenAI).

Ces modèles respectent moins bien un schéma que Claude. La boucle ci-dessous valide chaque réponse
(JSON + modèle Pydantic du prompt) ; en cas d'échec, elle renvoie au modèle sa réponse et la liste
des erreurs, et lui demande de corriger, au plus `repairs` fois. La réponse retenue est revalidée
par `LlmService` : rien d'invalide n'est utilisé.
"""
from __future__ import annotations

import copy
import json
import re
import time
from abc import abstractmethod
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from app.llm.prompts import Prompt
from app.llm.provider import LlmOutputRejected, LlmProvider, LlmRawResult

_THINK = re.compile(r"<think>.*?</think>", re.S)
_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.S)


def inline_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """Remplace les `$ref` vers `$defs` par leur contenu : la conversion schéma -> grammaire est plus sûre."""
    defs = schema.get("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node and node["$ref"].startswith("#/$defs/"):
                return walk(copy.deepcopy(defs[node["$ref"].split("/")[-1]]))
            return {k: walk(v) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


def clean_json_text(content: str) -> str:
    """Retire un bloc de réflexion <think> et des balises ```json éventuels autour du JSON."""
    text = _THINK.sub("", content or "").strip()
    if m := _FENCE.match(text):
        text = m.group(1)
    return text


@dataclass
class ChatReply:
    text: str
    truncated: bool = False
    tokens_in: int = 0
    tokens_out: int = 0
    thinking_chars: int = 0
    """Longueur d'un éventuel raisonnement renvoyé malgré `think: false` (doit rester 0)."""


class RepairingJsonProvider(LlmProvider):
    model: str
    repairs: int = 2
    label: str = "modèle"

    @abstractmethod
    def _chat(self, messages: list[dict[str, str]], schema: dict[str, Any], max_tokens: int | None) -> ChatReply:
        """Un appel au modèle."""

    def _model_label(self) -> str:
        return f"{self.name}:{self.model}"

    def complete_json(self, prompt: Prompt, variables: dict[str, Any], schema: dict[str, Any]) -> LlmRawResult:
        t0 = time.perf_counter()
        fmt = inline_refs(schema)
        messages = []
        if prompt.system:
            messages.append({"role": "system", "content": prompt.system})
        messages.append({"role": "user", "content": prompt.render(variables)})
        last_error = "réponse vide"
        usage = {"tokens_in": 0, "tokens_out": 0, "thinking_chars": 0, "attempts": 0}
        for attempt in range(self.repairs + 1):
            reply = self._chat(messages, fmt, prompt.max_output_tokens)
            usage["attempts"] += 1
            usage["tokens_in"] += reply.tokens_in
            usage["tokens_out"] += reply.tokens_out
            usage["thinking_chars"] += reply.thinking_chars
            content = reply.text
            try:
                output = json.loads(clean_json_text(content))
                prompt.output_model.model_validate(output)
                return LlmRawResult(output=output, model=self._model_label(),
                                    latency_ms=int((time.perf_counter() - t0) * 1000), cost=0.0, usage=usage)
            except json.JSONDecodeError as exc:
                if reply.truncated:
                    # une nouvelle tentative serait aussi longue : on abandonne cet appel tout de suite
                    raise LlmOutputRejected(
                        f"réponse du {self.label} tronquée (plafond de {prompt.max_output_tokens} jetons "
                        "ou contexte atteint)") from exc
                last_error = f"JSON invalide : {exc.msg} (position {exc.pos})"
            except ValidationError as exc:
                last_error = "; ".join(
                    f"{'.'.join(str(p) for p in e['loc'])} : {e['msg']}" for e in exc.errors()[:8])
            if attempt < self.repairs:
                messages += [{"role": "assistant", "content": (content or "")[:12000]},
                             {"role": "user", "content": (
                                 "Ta réponse ne respecte pas le schéma demandé. Erreurs : " + last_error
                                 + ". Renvoie UNIQUEMENT le JSON complet et corrigé, conforme au schéma, "
                                   "sans texte autour.")}]
        raise LlmOutputRejected(f"Sortie du {self.label} invalide après {self.repairs + 1} essai(s) : {last_error}")
