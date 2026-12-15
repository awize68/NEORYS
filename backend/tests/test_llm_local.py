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
from app.services.documents import parse_document
from tests.conftest import DATA_DIR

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
    assert seen["options"]["num_ctx"] == 8192 and seen["options"]["num_predict"] == 3072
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
        kprop = body["format"]["properties"]["elements"]["items"]["properties"]["kind"]
        kinds = kprop.get("enum") or [kprop["const"]]
        prompt = body["prompt"]
        log.append((kinds[0], prompt))
        if "exercise" in kinds:
            return httpx.Response(200, json={"response": "pas du JSON", "done_reason": "stop"})
        anchor, text = _BLOCK.findall(prompt)[0]
        el = {"kind": kinds[0], "label": f"Identifier {kinds[0]}", "content": text[:200], "source_block": anchor,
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
    assert len(plan.steps) == len(FOCUS_GROUPS) * n
    ref = plan.steps[0].variables
    assert ref["catalog"] == "C1 Résoudre; K01 Inconnue" and ref["_replay_key"] == "abc-referentiel-w1"
    # tout ce qui précède « Types demandés » est commun aux trois groupes du morceau (préfixe réutilisé)
    rendered = [PROMPTS[st.prompt_id].render(st.variables).split("Types demandés")[0] for st in plan.steps[:4]]
    assert len(set(rendered)) == 1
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
    assert run.steps_total == len(log) - 2 * (run.steps_total // 4)  # 2 réparations par appel « activités »
    assert run.steps_done == run.steps_total and len(progress) == run.steps_total + 1
    windows = run.steps_total // 4
    # « activités » toujours invalide : sautée et signalée, le reste est conservé
    assert run.error.startswith(f"{windows} appel(s) sur {run.steps_total} sans sortie valide")
    items = db.scalars(select(m.ExtractedItem).where(m.ExtractedItem.run_id == run.id)).all()
    # dédoublonnage : un même intitulé par type, quel que soit le nombre de morceaux
    assert sorted(i.kind for i in items) == sorted(["objective", "definition", "misconception"])
    assert all(i.sourced and i.status == "proposed" for i in items)
    assert res.processing_status == "extracted"


# --------------------------------------------------------------------------- non-régression qwen3.5:9b
# Premier essai réel (qwen3.5:9b sur CPU, cours de démonstration, prompt découpé v2) : 28 « compétences »
# pour 6 attendues, précision 69 %. Les intitulés ci-dessous sont ceux de cette sortie ; les blocs sources
# sont ceux du cours où ils figurent. Le post-traitement doit les trier sans intervention.
QWEN35_REAL_RUN = [
    ("Objectifs du chapitre", "b002", None, None),                                        # titre : écarté
    ("Utiliser une équation ou une inéquation pour résoudre un problème", "b003", None, "competency"),
    ("Vérifier une solution", "b027", None, "competency"),
    ("Conservation du sens de l'inégalité", "b033", None, "concept"),                      # propriété
    ("Changement du sens de l'inégalité", "b033", None, "concept"),
    ("Vérifier si un nombre est solution", "b054", None, "exercise"),                     # bloc d'exercice
    ("Résoudre 4x ≥ −12 et représenter les solutions", "b056", None, "exercise"),         # énoncé chiffré
    ("Calculer le nombre maximum de séances", "b059", None, "exercise"),
    ("Vérifier une affirmation sur les inéquations", "b060", None, "exercise"),
    ("Résoudre une équation du premier degré", "b003", "C3", "competency"),
    ("Résoudre une équation", "b021", "C3", None),                                        # même code : regroupé
    ("Résoudre 3x > 9", "b035", None, "example"),                                         # exemple résolu
]


def test_small_model_competencies_are_sorted_deterministically():
    from app.llm.prompts import ExtractedElement
    from app.services.extraction import group_competencies, normalize_small_model_element

    chunks = parse_document((DATA_DIR / "demo" / "documents" / "cours-equations.docx").read_bytes(), ".docx")
    blocks = {c.anchor: (c.kind, c.text) for c in chunks}
    kept = []
    for label, block, code, _ in QWEN35_REAL_RUN:
        data = {"kind": "competency", "label": label, "content": "", "source_block": block,
                "source_quote": label[:20], "match_code": code, "rationale": ""}
        out = normalize_small_model_element(data, blocks)
        if out is not None:
            kept.append(ExtractedElement.model_validate(out))
    grouped = group_competencies(kept)
    got = {e.label: e.kind for e in grouped}
    expected = {label: kind for label, _, _, kind in QWEN35_REAL_RUN if kind}
    assert got == expected
    assert sum(e.kind == "competency" for e in grouped) == 3  # au lieu de 12 dans cet extrait


def test_misconceptions_have_their_own_call_with_explicit_cues():
    from types import SimpleNamespace

    from app.services.extraction import plan_extraction

    chunks = [SimpleNamespace(anchor="b001", kind="paragraph", text="Point de vigilance. Attention au signe.")]
    plan = plan_extraction(_ollama(lambda r: None), "Cours", "3e", chunks, {}, "abc")
    groups = [st.prompt_id.removeprefix("extract_focused_") for st in plan.steps]
    assert groups == ["referentiel", "notions", "erreurs", "activites"]
    help_ = plan.steps[2].variables["kinds_help"]
    assert "Point de vigilance" in help_ and "Attention" in help_ and "le sens change" in help_
    assert "PAS un exercice" in plan.steps[0].variables["kinds_help"]


# --------------------------------------------------------------------------- réponses coupées (essai réel n° 2)
# Deuxième essai réel (qwen3.5:9b, prompt v4, plafond 1 536 jetons) : 12 éléments, AUCUNE compétence ni aucun
# prérequis ni exercice. Les appels « référentiel » et « activités », les plus longs, étaient coupés au plafond,
# puis rejetés en bloc. Désormais : plafond 3 072 et récupération des éléments complets d'une réponse coupée.
def _el_json(kind, label, block, quote, code=None):
    return {"kind": kind, "label": label, "content": "", "source_block": block, "source_quote": quote,
            "match_code": code}


def test_truncated_answer_keeps_complete_elements():
    els = [_el_json("concept", "Inconnue", "b001", "inconnue"), _el_json("definition", "Équation", "b002", "Une")]
    cut = json.dumps({"elements": els})[:-2] + ', {"kind": "concept", "label": "Sol'  # coupée dans le 3e

    def handler(req):
        return httpx.Response(200, json={"response": cut, "done_reason": "length",
                                         "prompt_eval_count": 900, "eval_count": 3072})

    svc = LlmService(_ollama(handler))
    out, _ = svc.run("extract_focused_notions", VARS)
    assert [e.label for e in out.elements] == ["Inconnue", "Équation"] and svc.last_truncated
    assert svc.usage["tokens_out"] == 3072


def test_rejected_calls_still_count_their_tokens():
    def handler(req):
        return httpx.Response(200, json={"response": "pas du JSON", "done_reason": "stop",
                                         "prompt_eval_count": 100, "eval_count": 7})

    svc = LlmService(_ollama(handler, repairs=1))
    with pytest.raises(LlmOutputInvalid):
        svc.run("extract_focused_notions", VARS)
    assert svc.usage["attempts"] == 2 and svc.usage["tokens_in"] == 200 and svc.usage["tokens_out"] == 14


def test_long_groups_cut_at_the_cap_no_longer_lose_competencies():
    from app.services.extraction import plan_extraction, run_plan

    chunks = parse_document((DATA_DIR / "demo" / "documents" / "cours-equations.docx").read_bytes(), ".docx")
    caps = []

    def handler(req):
        body = json.loads(req.content)
        caps.append(body["options"]["num_predict"])
        kp = body["format"]["properties"]["elements"]["items"]["properties"]["kind"]
        kinds = kp.get("enum") or [kp["const"]]
        if "competency" in kinds:  # réponse longue, coupée au plafond après 2 éléments complets
            els = [_el_json("objective", "Résoudre une équation du premier degré", "b003", "résoudre une équation",
                            "C3"),
                   _el_json("prerequisite", "Calculer avec les nombres relatifs", "b004", "Calculer avec les", "P1")]
            text = json.dumps({"elements": els})[:-2] + ', {"kind": "competency", "label": "Rés'
            return httpx.Response(200, json={"response": text, "done_reason": "length"})
        if "exercise" in kinds:
            text = json.dumps({"elements": [_el_json("exercise", "Résoudre x − 7 = 12", "b047", "x − 7 = 12")]})
            return httpx.Response(200, json={"response": text[:-2] + ", {", "done_reason": "length"})
        return httpx.Response(200, json={"response": json.dumps({"elements": []}), "done_reason": "stop"})

    plan = plan_extraction(_ollama(handler), "Cours", "3e", chunks, {}, None)
    result = run_plan(LlmService(_ollama(handler)), plan)
    kinds = sorted(e.kind for e in result.extraction.elements)
    assert kinds == ["exercise", "objective", "prerequisite"]
    assert not result.skipped and len(result.truncated) == 2
    assert set(caps) == {3072}


# Troisième essai réel (qwen3.5:9b, après correction des réponses coupées) : rappel 100 % sur compétences et
# prérequis, mais des erreurs types rangées en compétences ou en notions. Intitulés tels que produits.
QWEN35_RUN3 = [
    ("competency", "Transposer un terme sans changement de signe", "M01"),
    ("competency", "Diviser par un nombre négatif sans changer le sens de l'inégalité (erreur à éviter)", "M02"),
    ("concept", "Soustraction du coefficient au lieu d'une division (erreur à éviter)", "M03"),
    ("concept", "Erreur de signe lors de la division par un coefficient négatif", "M04"),
    ("concept", "Solution non interprétée dans le contexte (problème)", "M07"),
    ("concept", "Inversion du quotient (division par négatif)", "M08"),
    ("misconception", "Oubli du changement de signe en transposant", "M01"),  # doublon de M01 : regroupé
    ("competency", "Utiliser une équation ou une inéquation pour résoudre un problème", None),
    ("concept", "Règles de conservation de l'inégalité", None),
    ("concept", "Nombre non nul", None),
]


def test_errors_described_as_skills_or_notions_become_misconceptions(pack):
    from app.llm.prompts import ExtractedElement
    from app.services.extraction import group_misconceptions, normalize_small_model_element, resolve_match
    from app.services.extraction_eval import catalog_from_pack

    catalog = catalog_from_pack(pack)
    els = []
    for kind, label, _ in QWEN35_RUN3:
        d = normalize_small_model_element({"kind": kind, "label": label, "content": "", "source_block": "b001",
                                           "source_quote": "x", "match_code": None, "rationale": ""}, {})
        els.append(ExtractedElement.model_validate(d))
    grouped = group_misconceptions(els, catalog)
    mis = {resolve_match(e.kind, e.label, e.content, None, catalog)[0] for e in grouped if e.kind == "misconception"}
    assert mis == {code for _, _, code in QWEN35_RUN3 if code}
    assert sum(e.kind == "misconception" for e in grouped) == 6  # le doublon de M01 est regroupé
    assert "(erreur à éviter)" not in " ".join(e.label for e in grouped)
    others = {e.label: e.kind for e in grouped if e.kind != "misconception"}
    assert others == {"Utiliser une équation ou une inéquation pour résoudre un problème": "competency",
                      "Règles de conservation de l'inégalité": "concept", "Nombre non nul": "concept"}
