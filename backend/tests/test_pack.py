"""Lecture et validation d'un pack (sans base de données)."""
from __future__ import annotations

import shutil

import pytest
import yaml

from app.packs.yaml_source import PackInvalid, read_and_validate, read_pack_dir, validate_pack
from tests.conftest import PACK_DIR


def test_reference_pack_is_valid(pack):
    assert pack.manifest.domain_engine.id == "algebra.linear_1var"
    assert set(pack.competencies) == {"C1", "C2", "C3", "C4", "C5", "C6"}
    assert validate_pack(pack).ok


def test_assessment_items_reuse_activity_structure(pack):
    q5 = pack.items["A1-Q5"]
    assert q5.role == "assessment" and q5.assessment_id == "A1" and q5.math["relation"]


@pytest.fixture
def pack_copy(tmp_path):
    dst = tmp_path / "pack"
    shutil.copytree(PACK_DIR, dst)
    return dst


def _edit(path, fn):
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    fn(data)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def test_unknown_reference_rejects_pack(pack_copy):
    _edit(pack_copy / "misconceptions.yaml", lambda d: d["misconceptions"][0]["competencies"].append("C99"))
    with pytest.raises(PackInvalid) as exc:
        read_and_validate(pack_copy)
    assert any("C99" in e for e in exc.value.errors)


def test_wrong_expected_solution_rejects_pack(pack_copy):
    def broken(d):
        e01 = next(a for a in d["activities"] if a["id"] == "E01")
        e01["expected"]["solution"] = "6"
    _edit(pack_copy / "activities.yaml", broken)
    report = validate_pack(read_pack_dir(pack_copy))
    assert any(e.startswith("E01 : solution attendue") for e in report.errors)


def test_competency_cycle_is_detected(pack_copy):
    def cycle(d):
        next(c for c in d["competencies"] if c["id"] == "C1")["requires"] = ["C3"]
    _edit(pack_copy / "competencies.yaml", cycle)
    report = validate_pack(read_pack_dir(pack_copy))
    assert any("cycle" in e for e in report.errors)
