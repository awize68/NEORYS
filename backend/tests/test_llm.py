"""Interface LLM : sorties structurées validées par schéma, fournisseur remplaçable."""
from __future__ import annotations

import pytest

from app.llm.prompts import PROMPTS
from app.llm.provider import LlmOutputInvalid, LlmProvider, LlmRawResult, LlmService, OfflineProvider


class BrokenProvider(LlmProvider):
    name = "broken"

    def complete_json(self, prompt, variables, schema):
        return LlmRawResult(output={"unexpected": True}, model="fake")


def test_offline_provider_returns_validated_reference_text():
    out, call = LlmService(OfflineProvider()).run("explain_intervention_for_student", {
        "intervention_code": "I01", "reference_explanation": "  Une balance.  ", "misconception_label": "M01"})
    assert out.text == "Une balance." and out.source_intervention == "I01"
    assert call is None  # pas de base : pas de journal


def test_invalid_output_is_rejected():
    with pytest.raises(LlmOutputInvalid):
        LlmService(BrokenProvider()).run("explain_intervention_for_student", {
            "intervention_code": "I01", "reference_explanation": "x", "misconception_label": ""})


def test_prompts_are_versioned_and_render():
    p = PROMPTS["explain_intervention_for_student"]
    assert p.version >= 1
    assert "Une balance" in p.render({"misconception_label": "M01", "reference_explanation": "Une balance"})
