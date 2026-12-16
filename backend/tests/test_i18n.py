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
