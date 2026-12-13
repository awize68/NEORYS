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
from app.llm.prompts import FOCUS_GROUPS, PROMPTS
from app.llm.provider import LlmOutputInvalid, LlmService, LlmUnavailable, OfflineProvider

VARS = {"title": "t", "level": "n", "chunks": "[b001] x", "kinds_help": "", "catalog": "", "example": ""}


def _ollama(handler, **kw) -> OllamaProvider:
    return OllamaProvider(client=httpx.Client(transport=httpx.MockTransport(handler)), **kw)


@pytest.mark.parametrize("endpoint", ["generate", "chat"])
def test_ollama_sends_schema_in_format_without_thinking(endpoint):
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen.update(json.loads(req.content))
        seen["url"] = str(req.url)
        text = json.dumps({"elements": []})
        data = {"response": text} if endpoint == "generate" else {"message": {"content": text}}
        return httpx.Response(200, json={**data, "done_reason": "stop"})

    prov = _ollama(handler, base_url="http://192.168.1.19:11434/", model="qwen3.5:9b", endpoint=endpoint)
    out, _ = LlmService(prov).run("extract_focused_notions", {"title": "t", "level": "n", "chunks": "[b001] x",
                                                              "kinds_help": "", "catalog": "", "example": ""})
    assert out.elements == []
    assert seen["url"] == f"http://192.168.1.19:11434/api/{endpoint}"
    assert seen["model"] == "qwen3.5:9b" and seen["think"] is False and seen["stream"] is False
    assert seen["options"]["num_ctx"] == 8192 and seen["options"]["num_predict"] == 1536
    fmt = seen["format"]
    assert "$defs" not in json.dumps(fmt)  # références incorporées
    assert fmt["properties"]["elements"]["items"]["properties"]["kind"]["enum"] == list(FOCUS_GROUPS["notions"])
    if endpoint == "generate":
        assert seen["system"].startswith("Tu analyses") and "[b001] x" in seen["prompt"] and "messages" not in seen
    else:
        assert seen["messages"][0]["role"] == "system"


def test_ollama_repairs_an_invalid_answer():
    prompts = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        prompts.append(body["prompt"])
        content = '{"elements": [{"kind": "fruit"}]}' if len(prompts) == 1 else json.dumps({"elements": [
            {"kind": "concept", "label": "Inconnue", "content": "", "source_block": "b001",
             "source_quote": "inconnue", "match_code": None}]})
        return httpx.Response(200, json={"response": content, "done_reason": "stop"})

    out, _ = LlmService(_ollama(handler)).run("extract_focused_notions", {
        "title": "t", "level": "n", "chunks": "", "kinds_help": "", "catalog": "", "example": ""})
    assert len(prompts) == 2 and out.elements[0].label == "Inconnue"
    # en mode generate, la conversation est mise à plat : consigne, réponse fautive, erreurs
    assert prompts[1].startswith(prompts[0])
    assert "--- Ta réponse précédente ---" in prompts[1] and '"fruit"' in prompts[1]
    assert "ne respecte pas le schéma" in prompts[1] and "kind" in prompts[1].split("Correction demandée")[1]


def test_ollama_gives_up_after_repairs_and_nothing_is_used():
    n = []

    def handler(req):
        n.append(1)
        return httpx.Response(200, json={"response": '{"elements": [{"kind": "fruit"}]}', "done_reason": "stop"})

    with pytest.raises(LlmOutputInvalid, match="après 2 essai"):
        LlmService(_ollama(handler, repairs=1)).run("extract_focused_notions", VARS)
    assert len(n) == 2


def test_truncated_answer_is_not_retried():
    n = []

    def handler(req):
        n.append(1)
        return httpx.Response(200, json={"response": '{"elements": [{"kind', "done_reason": "length"})

    with pytest.raises(LlmOutputInvalid, match="tronquée"):
        LlmService(_ollama(handler, repairs=2)).run("extract_focused_notions", VARS)
    assert len(n) == 1  # une nouvelle tentative serait aussi longue


def test_usage_tokens_and_leaked_thinking_are_counted():
    def handler(req):
        return httpx.Response(200, json={"response": json.dumps({"elements": []}), "thinking": "hmm" * 10,
                                         "prompt_eval_count": 812, "eval_count": 9, "done_reason": "stop"})

    svc = LlmService(_ollama(handler))
    svc.run("extract_focused_notions", VARS)
    assert svc.usage["tokens_in"] == 812 and svc.usage["tokens_out"] == 9 and svc.usage["thinking_chars"] == 30


def test_answers_are_cached_by_prompt_text_and_model(tmp_path):
    n = []

    def handler(req):
        n.append(json.loads(req.content)["model"])
        return httpx.Response(200, json={"response": json.dumps({"elements": []}), "done_reason": "stop"})

    svc = LlmService(_ollama(handler), cache_dir=tmp_path, use_cache=True)
    svc.run("extract_focused_notions", VARS)
    svc.run("extract_focused_notions", VARS)  # même texte, même modèle : servi par le cache
    assert n == ["qwen3.5:9b"] and svc.usage["cache_hits"] == 1 and svc.usage["model_calls"] == 1
    svc.run("extract_focused_notions", {**VARS, "chunks": "[b001] autre texte"})  # autre texte : appel
    other = LlmService(_ollama(handler, model="qwen3:4b"), cache_dir=tmp_path, use_cache=True)
    other.run("extract_focused_notions", VARS)  # autre modèle : appel
    assert n == ["qwen3.5:9b", "qwen3.5:9b", "qwen3:4b"]
    # un fournisseur sans identité (rejeu) n'utilise jamais le cache
    assert LlmService(OfflineProvider(None), cache_dir=tmp_path, use_cache=True)._cache_path(
        PROMPTS["extract_focused_notions"], VARS, {}) is None


def test_ollama_errors_are_actionable():
    def missing(req):
        return httpx.Response(404, json={"error": "model 'qwen3:4b' not found"})

    with pytest.raises(LlmUnavailable, match="ollama pull qwen3:4b"):
        _ollama(missing, model="qwen3:4b")._chat([{"role": "user", "content": "x"}], {}, None)

    def down(req):
        raise httpx.ConnectError("refused")

    with pytest.raises(LlmUnavailable, match="host.docker.internal"):
        _ollama(down)._chat([{"role": "user", "content": "x"}], {}, None)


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
        prov._chat([{"role": "user", "content": "x"}], {}, None)


def test_settings_accept_documented_variable_names(monkeypatch):
    from app.config import get_settings
    from app.llm.provider import get_provider

    for k, v in {"LLM_PROVIDER": "ollama", "OLLAMA_BASE_URL": "http://host.docker.internal:11434",
                 "OLLAMA_MODEL": "qwen3:4b", "LLM_TIMEOUT_SECONDS": "900"}.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    try:
        p = get_provider()
        assert isinstance(p, OllamaProvider) and p.small_model
        assert p.base_url == "http://host.docker.internal:11434" and p.model == "qwen3:4b"
        assert p.num_ctx == 8192 and p.think is False and p.timeout_s == 900 and p.endpoint == "generate"
        assert get_provider(model="qwen3.5:9b").model == "qwen3.5:9b"
        monkeypatch.delenv("OLLAMA_MODEL")
        get_settings.cache_clear()
        assert get_provider().model == "qwen3.5:9b"  # défaut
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
        prompt = body["prompt"]
        log.append((kinds[0], prompt))
        if "exercise" in kinds:
            return httpx.Response(200, json={"response": "pas du JSON", "done_reason": "stop"})
        anchor, text = _BLOCK.findall(prompt)[0]
        el = {"kind": kinds[0], "label": f"{kinds[0]} répété", "content": text[:200], "source_block": anchor,
              "source_quote": " ".join(text.split()[:4]), "match_code": None}
        return httpx.Response(200, json={"response": json.dumps({"elements": [el]}), "done_reason": "stop"})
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
    n = len(chunk_windows(chunks, 8000))
    assert len(plan.steps) == 3 * n
    ref = plan.steps[0].variables
    assert ref["catalog"] == "C1 Résoudre; K01 Inconnue" and ref["_replay_key"] == "abc-referentiel-w1"
    # tout ce qui précède « Types demandés » est commun aux trois groupes du morceau (préfixe réutilisé)
    rendered = [PROMPTS[st.prompt_id].render(st.variables).split("Types demandés")[0] for st in plan.steps[:3]]
    assert rendered[0] == rendered[1] == rendered[2]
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
