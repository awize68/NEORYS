"""Packs pays (lot S4) : format et validateur, pack générique, pack France, cascade, chapitres ↔ programmes."""
from __future__ import annotations

import shutil
import uuid

import pytest
import yaml

from app import models as m
from app.country_packs import service
from app.country_packs.loader import CountryPackError, check, get_pack, load_folder, packs_root
from app.services import administration as adm
from app.tenancy import settings as st


def test_shipped_packs_are_valid():
    for code in ("generic", "fr"):
        pack, problems = service.validate(code)
        assert pack is not None, problems
    generic = get_pack(None)
    assert [lv.cite for lv in generic.structure.levels] == list(range(9))  # de la petite enfance au doctorat
    assert get_pack("fr").grading.max == 20


def test_validator_reports_every_problem(tmp_path):
    bad = tmp_path / "xx"
    shutil.copytree(packs_root() / "fr", bad)
    cur = yaml.safe_load((bad / "curriculum.yaml").read_text())
    cur["expectations"][0]["level"] = "7e"
    cur["expectations"][1]["covered_by"].append({"pack": "maths-equations-inequations-1", "competency": "C99"})
    (bad / "curriculum.yaml").write_text(yaml.safe_dump(cur, allow_unicode=True))
    with pytest.raises(CountryPackError, match="niveau inconnu 7e"):
        load_folder(bad)
    cur["expectations"][0]["level"] = "4e"
    (bad / "curriculum.yaml").write_text(yaml.safe_dump(cur, allow_unicode=True))
    pack = load_folder(bad)
    assert check(pack, service.chapter_competencies()) == [
        "curriculum.FR-C4-MATH-ALG-2 : compétence inconnue maths-equations-inequations-1/C99"]
    (bad / "grading.yaml").write_text("scale: notes\n")
    with pytest.raises(CountryPackError, match="grading.scale"):
        load_folder(bad)


def _school(db, country: str, kind: str) -> m.Institution:
    if db.get(m.Country, country) is None:
        db.add(m.Country(code=country, name=country, default_locale="fr"))
        db.flush()
    org = m.Organization(code=f"ORG-{uuid.uuid4().hex[:6]}", name="Réseau", kind="network", country_code=country)
    db.add(org)
    db.flush()
    inst = m.Institution(code=f"INST-{uuid.uuid4().hex[:6]}", name=kind, type=kind, country=country,
                         organization_id=org.id)
    db.add(inst)
    db.flush()
    return inst


def test_a_primary_school_and_a_university_start_with_the_generic_pack(db):
    primary, university = _school(db, "KE", "primary"), _school(db, "KE", "university")
    levels = adm.levels(db, primary)
    assert levels[1]["code"] == "cite-1" and st.resolve(db, "levels.catalog", primary.id).source == "pack:generic@1.0"
    cm1 = adm.create_group(db, primary, "Primaire 4 A", "cite-1")
    l1 = adm.create_group(db, university, "Licence 1 groupe 2", "cite-6")
    disciplines = {c.discipline for c in db.query(m.Course).filter(m.Course.group_id.in_([cm1.id, l1.id]))}
    assert "mathematiques" in disciplines  # un dossier par matière du niveau, au primaire comme à l'université
    # l'établissement garde la main : ses propres niveaux remplacent ceux du pack
    adm.set_levels(db, university, [{"code": "L1", "label": "Licence 1", "subjects": ["informatique"]}])
    assert [x["code"] for x in adm.levels(db, university)] == ["L1"]


def test_choosing_the_country_pack_changes_the_whole_country(db):
    inst = _school(db, "FR", "college")
    service.assign(db, "FR", "fr")
    try:
        r = st.resolve(db, "levels.catalog", inst.id)
        assert r.source == "pack:fr@1.0" and [x["code"] for x in r.value][8:12] == ["6e", "5e", "4e", "3e"]
        assert "technologie" in next(x for x in r.value if x["code"] == "3e")["subjects"]
        _school(db, "KE", "primary")
        with pytest.raises(CountryPackError, match="pays FR"):
            service.assign(db, "KE", "fr")
    finally:
        service.assign(db, "FR", None)
    assert st.resolve(db, "levels.catalog", inst.id).source == "pack:generic@1.0"


def test_the_same_chapter_serves_two_programmes(seeded_db):
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    tok = client.post("/api/auth/login", json={"username": "martin", "password": "demo"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    progs = client.get("/api/country-packs/chapters/maths-equations-inequations-1", headers=h).json()["programmes"]
    assert {p["pack"] for p in progs} == {"generic@1.0", "fr@1.0"}
    fr = next(p for p in progs if p["pack"] == "fr@1.0")
    assert fr["levels"] == ["3e", "4e"] and len(fr["expectations"]) == 4
    detail = client.get("/api/country-packs/fr", headers=h).json()
    assert detail["legal"]["authority"] == "CNIL" and all(e["covered"] for e in detail["curriculum"]["expectations"])
    assert client.get("/api/country-packs/zz", headers=h).status_code == 404
    assert {p["code"] for p in client.get("/api/country-packs", headers=h).json()["packs"]} >= {"generic", "fr"}
