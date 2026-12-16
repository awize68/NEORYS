"""Internationalisation (lot S3) : nombres selon la langue, langue du compte."""
from __future__ import annotations

import pytest

from app.i18n.numbers import format_number, to_machine


@pytest.mark.parametrize(("text", "locale", "expected"), [
    ("2x + 1,5 = 4", "fr-FR", "2x + 1.5 = 4"),
    ("x = 2.5", "fr", "x = 2.5"),
    ("x = 1 500", "fr", "x = 1500"),
    ("x = 1 500,25", "fr", "x = 1500.25"),
    ("x = 1,500", "en-GB", "x = 1500"),
    ("x = 12,345,678.5", "en", "x = 12345678.5"),
    ("x = 1,5", "en", "x = 1.5"),
    ("x = 2 300", "en", "x = 2 300"),
    ("س = ٣٫٥", "ar", "س = 3.5"),
    ("x = ١٢٬٥٠٠", "ar-EG", "x = 12500"),
    ("x = ۴", "fa", "x = 4"),
    ("x = १२", "hi", "x = 12"),
])
def test_numbers_are_read_according_to_the_chapter_language(text, locale, expected):
    assert to_machine(text, locale) == expected


def test_numbers_are_written_according_to_the_language():
    assert format_number(2.5, "fr") == "2,5"
    assert format_number(2.5, "en-US") == "2.5"


def test_engine_reads_the_answer_in_the_language_of_the_chapter():
    from app.domain_engines.algebra_linear.engine import parse
    from app.i18n.numbers import use_locale

    use_locale("en")
    assert float(parse("1,500")) == 1500
    use_locale("fr")
    assert float(parse("1,5")) == 1.5
    assert float(parse("٣٫٥")) == 3.5


def test_each_person_chooses_a_language_among_those_of_the_school(seeded_db):
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    tok = client.post("/api/auth/login", json={"username": "ines", "password": "demo"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    me = client.get("/api/auth/me", headers=h).json()
    assert me["locale"] == "fr" and me["locales"] == ["fr", "en", "ar"]
    assert client.patch("/api/auth/me", headers=h, json={"locale": "en"}).json()["locale"] == "en"
    assert client.get("/api/auth/me", headers=h).json()["locale"] == "en"
    assert client.patch("/api/auth/me", headers=h, json={"locale": "de"}).status_code == 422
    assert client.patch("/api/auth/me", headers=h, json={"locale": None}).json()["locale"] == "fr"


# --------------------------------------------------------------------------- textes du serveur (S3, partie 2)
def test_server_catalogue_is_complete_and_placeholders_match():
    import re

    from app.i18n.catalog import CATALOG

    for key, row in CATALOG.items():
        assert row[0] and row[1], f"{key} : français et anglais obligatoires"
        langs = zip(("fr", "en", "ar"), row, strict=False)
        names = {lang: set(re.findall(r"\{(\w+)\}", text)) for lang, text in langs if text}
        # pluriel : la forme « un » peut écrire le nombre en toutes lettres (arabe)
        ref = names["fr"]
        for lang, found in names.items():
            assert found <= ref | {"count"} and (key.endswith("_one") or found >= ref - {"count"}), (key, lang)


def test_server_texts_follow_the_language_of_the_request():
    from app.i18n.messages import parse_accept_language, tr, ui_language

    assert tr("hint.level.2") == "Où regarder"  # hors requête : français
    with ui_language("en"):
        assert tr("hint.level.2") == "Where to look"
        assert tr("hint.progress", count=1, n=1, total=3) == "1 line right out of 3"
    with ui_language("ar"):
        assert tr("hint.level.2") == "أين تنظر"
    with ui_language("de"):
        assert tr("hint.level.2") == "Où regarder"
    assert tr("cle.inconnue") == "cle.inconnue"
    assert parse_accept_language("ar-MA,ar;q=0.9") == "ar"
    assert parse_accept_language("de-DE,en;q=0.8") == "en"
    assert parse_accept_language(None) == "fr"


def test_tutor_answers_in_the_language_of_the_student(seeded_db):
    from fastapi.testclient import TestClient

    from app.main import app
    from tests.test_hints import login

    client = TestClient(app)
    ines = login(client, "ines")
    work = {"activity": "E01", "steps": ["3x + 5 = 20", "3x = 20 + 5"]}
    fr = client.post("/api/tutor/check", json=work, headers=ines).json()
    en = client.post("/api/tutor/check", json=work, headers=ines | {"Accept-Language": "en"}).json()
    ar = client.post("/api/tutor/check", json=work, headers=ines | {"Accept-Language": "ar"}).json()
    assert "Ta 1re ligne est juste" in fr["message"]
    assert "Your 1st line is right" in en["message"]
    assert "سطرك الأول صحيح" in ar["message"]
    assert [x["status"] for x in en["lines"]] == [x["status"] for x in fr["lines"]]


def test_live_ai_explanations_are_asked_in_the_language_of_the_reader():
    from app.i18n.messages import ui_language
    from app.llm.prompts import PROMPTS
    from app.llm.provider import in_user_language

    p = PROMPTS["explain_with_sources"]
    assert in_user_language(p) is p
    with ui_language("ar"):
        assert "arabe" in in_user_language(p).system
        extract = PROMPTS["extract_course_structure"]
        assert in_user_language(extract) is extract
