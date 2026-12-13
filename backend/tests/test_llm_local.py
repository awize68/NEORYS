"""Fournisseurs ouverts (Ollama, API compatibles OpenAI) et extraction découpée pour petits modèles.

Aucun réseau : les serveurs sont simulés avec httpx.MockTransport. On vérifie la plomberie
(requête envoyée, sortie structurée, réparation, erreurs lisibles), pas la qualité d'un modèle.
"""
from __future__ import annotations

import json
import re

import httpx
import pytest

from app.llm.ollama_provider import OllamaProvider
from app.llm.openai_compat_provider import OpenAICompatProvider
from app.llm.prompts import FOCUS_GROUPS
from app.llm.provider import LlmOutputInvalid, LlmService, LlmUnavailable


def _ollama(handler, **kw) -> OllamaProvider:
    return OllamaProvider(client=httpx.Client(transport=httpx.MockTransport(handler)), **kw)


def test_ollama_sends_schema_in_format_without_thinking():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen.update(json.loads(req.content))
        seen["url"] = str(req.url)
        return httpx.Response(200, json={"message": {"content": json.dumps({"elements": []})}, "done_reason": "stop"})

    prov = _ollama(handler, base_url="http://host.docker.internal:11434/", model="qwen3:4b", num_ctx=8192)
    out, _ = LlmService(prov).run("extract_focused_notions", {"title": "t", "level": "n", "chunks": "[b001] x",
                                                              "kinds_help": "", "catalog": "", "example": ""})
    assert out.elements == []
    assert seen["url"] == "http://host.docker.internal:11434/api/chat"
    assert seen["model"] == "qwen3:4b" and seen["think"] is False and seen["stream"] is False
    assert seen["options"]["num_ctx"] == 8192
    fmt = seen["format"]
    assert "$defs" not in json.dumps(fmt)  # références incorporées
    assert fmt["properties"]["elements"]["items"]["properties"]["kind"]["enum"] == list(FOCUS_GROUPS["notions"])
    assert seen["messages"][0]["role"] == "system"


def test_ollama_repairs_an_invalid_answer():
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        calls.append(body["messages"])
        content = '{"elements": [{"kind": "fruit"}]}' if len(calls) == 1 else json.dumps({"elements": [
            {"kind": "concept", "label": "Inconnue", "content": "", "source_block": "b001",
             "source_quote": "inconnue", "match_code": None}]})
        return httpx.Response(200, json={"message": {"content": content}, "done_reason": "stop"})

    out, _ = LlmService(_ollama(handler)).run("extract_focused_notions", {
        "title": "t", "level": "n", "chunks": "", "kinds_help": "", "catalog": "", "example": ""})
    assert len(calls) == 2 and out.elements[0].label == "Inconnue"
    repair = calls[1][-1]["content"]
    assert calls[1][-2]["role"] == "assistant" and "ne respecte pas le schéma" in repair and "kind" in repair


def test_ollama_gives_up_after_repairs_and_nothing_is_used():
    n = []

    def handler(req):
        n.append(1)
        return httpx.Response(200, json={"message": {"content": '{"elements": [{"kind'}, "done_reason": "length"})

    with pytest.raises(LlmOutputInvalid, match="tronquée"):
        LlmService(_ollama(handler, repairs=1)).run("extract_focused_notions", {
            "title": "t", "level": "n", "chunks": "", "kinds_help": "", "catalog": "", "example": ""})
    assert len(n) == 2


def test_ollama_errors_are_actionable():
    def missing(req):
        return httpx.Response(404, json={"error": "model 'qwen3:4b' not found"})

    with pytest.raises(LlmUnavailable, match="ollama pull qwen3:4b"):
        _ollama(missing, model="qwen3:4b")._chat([{"role": "user", "content": "x"}], {})

    def down(req):
        raise httpx.ConnectError("refused")

    with pytest.raises(LlmUnavailable, match="host.docker.internal"):
        _ollama(down)._chat([{"role": "user", "content": "x"}], {})


def test_openai_compat_falls_back_to_json_object_and_cleans_output():
    bodies, headers = [], []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        bodies.append(body)
        headers.append(req.headers.get("authorization"))
        if body["response_format"]["type"] == "json_schema":
            return httpx.Response(400, json={"error": {"message": "response_format json_schema not supported"}})
        content = "<think>je réfléchis</think>\n```json\n" + json.dumps({"elements": []}) + "\n```"
        return httpx.Response(200, json={"choices": [{"message": {"content": content}, "finish_reason": "stop"}]})

    prov = OpenAICompatProvider("https://api.example.test/v1/", "cle-de-test", "petit-modele",
                                client=httpx.Client(transport=httpx.MockTransport(handler)))
    out, _ = LlmService(prov).run("extract_focused_activites", {
        "title": "t", "level": "n", "chunks": "", "kinds_help": "", "catalog": "", "example": ""})
    assert out.elements == []
    assert [b["response_format"]["type"] for b in bodies] == ["json_schema", "json_object"]
    assert "Schéma JSON à respecter" in bodies[1]["messages"][-1]["content"]
    assert headers[0] == "Bearer cle-de-test" and bodies[0]["model"] == "petit-modele"
    # le repli est mémorisé : l'appel suivant passe directement en json_object
    LlmService(prov).run("extract_focused_activites", {
        "title": "t", "level": "n", "chunks": "", "kinds_help": "", "catalog": "", "example": ""})
    assert bodies[-1]["response_format"]["type"] == "json_object" and len(bodies) == 3


def test_openai_compat_rejected_key_is_explicit():
    prov = OpenAICompatProvider("https://api.example.test/v1", "mauvaise", "m",
                                client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(401))))
    with pytest.raises(LlmUnavailable, match="OPENAI_COMPAT_API_KEY"):
        prov._chat([{"role": "user", "content": "x"}], {})


def test_settings_accept_documented_variable_names(monkeypatch):
    from app.config import get_settings
    from app.llm.provider import get_provider

    for k, v in {"LLM_PROVIDER": "ollama", "OLLAMA_BASE_URL": "http://host.docker.internal:11434",
                 "OLLAMA_MODEL": "qwen3:8b", "LLM_TIMEOUT_SECONDS": "900"}.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    try:
        p = get_provider()
        assert isinstance(p, OllamaProvider) and p.small_model
        assert p.base_url == "http://host.docker.internal:11434" and p.model == "qwen3:8b"
        assert p.num_ctx == 8192 and p.think is False and p.timeout_s == 900
        assert get_provider(model="qwen3:4b").model == "qwen3:4b"
        monkeypatch.setenv("LLM_PROVIDER", "replay")
        get_settings.cache_clear()
        assert get_provider().name == "offline"
    finally:
        get_settings.cache_clear()


# --------------------------------------------------------------------------- extraction découpée
_BLOCK = re.compile(r"^\[(b\d+)\] \([^)]*\) (.+)$", re.M)


def _fake_qwen(log):
    """Simule un petit modèle : cite le premier bloc du morceau reçu ; ne sait pas faire les « activités »."""
    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        kinds = body["format"]["properties"]["elements"]["items"]["properties"]["kind"]["enum"]
        prompt = body["messages"][1]["content"]
        log.append((kinds[0], prompt))
        if "exercise" in kinds:
            return httpx.Response(200, json={"message": {"content": "pas du JSON"}, "done_reason": "stop"})
        anchor, text = _BLOCK.findall(prompt)[0]
        el = {"kind": kinds[0], "label": f"{kinds[0]} répété", "content": text[:200], "source_block": anchor,
              "source_quote": " ".join(text.split()[:4]), "match_code": None}
        return httpx.Response(200, json={"message": {"content": json.dumps({"elements": [el]})}, "done_reason": "stop"})
    return handler


def test_focused_plan_windows_and_groups(monkeypatch):
    from types import SimpleNamespace

    from app.services.extraction import FOCUSED_ID, chunk_windows, plan_extraction

    chunks = [SimpleNamespace(anchor=f"b{k:03d}", kind="heading" if k % 10 == 0 else "paragraph", text="x" * 400)
              for k in range(30)]
    windows = chunk_windows(chunks, 2000)
    assert sum(len(w) for w in windows) == 30 and all(sum(len(c.text) for c in w) <= 2000 for w in windows)
    catalog = {"C1": {"table": "competency", "label": "Résoudre"}, "K01": {"table": "concept", "label": "Inconnue"}}
    plan = plan_extraction(_ollama(lambda r: None), "Cours", "3e", chunks, catalog, "abc")
    assert plan.strategy == "focused" and plan.prompt_id == FOCUSED_ID
    n = len(chunk_windows(chunks, 5000))
    assert len(plan.steps) == 3 * n
    ref = plan.steps[0].variables
    assert "C1" in ref["catalog"] and "K01" not in ref["catalog"] and ref["_replay_key"] == "abc-referentiel-w1"
    assert "prerequisite" in ref["kinds_help"] and "definition" not in ref["kinds_help"]
    # un grand modèle (Claude) garde un seul appel sur tout le document
    single = plan_extraction(SimpleNamespace(small_model=False), "Cours", "3e", chunks, catalog, "abc")
    assert single.strategy == "single" and len(single.steps) == 1


def test_focused_extraction_end_to_end_with_progress(db):
    from sqlalchemy import select

    from app import models as m
    from app.services.extraction import FOCUSED_ID, extract_resource

    res = db.scalar(select(m.Resource).where(m.Resource.code == "RES-COURS"))
    log, progress = [], []
    run = extract_resource(db, res, LlmService(_ollama(_fake_qwen(log)), db), force=True,
                           on_progress=lambda: progress.append(1))
    assert run.status == "succeeded" and run.prompt_id == FOCUSED_ID
    assert run.steps_total == len(log) - 2 * (run.steps_total // 3)  # 2 réparations par appel « activités »
    assert run.steps_done == run.steps_total and len(progress) == run.steps_total + 1
    windows = run.steps_total // 3
    # « activités » toujours invalide : sautée et signalée, le reste est conservé
    assert run.error.startswith(f"{windows} appel(s) sur {run.steps_total} sans sortie valide")
    items = db.scalars(select(m.ExtractedItem).where(m.ExtractedItem.run_id == run.id)).all()
    # dédoublonnage : un même intitulé par type, quel que soit le nombre de morceaux
    assert sorted(i.kind for i in items) == sorted(["objective", "definition"])
    assert all(i.sourced and i.status == "proposed" for i in items)
    assert res.processing_status == "extracted"
