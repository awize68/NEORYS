"""Chargement et validation des packs pays (`data/country-packs/<code>/`)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from app.country_packs.schema import CountryPack


def packs_root() -> Path:
    """Dossier des packs pays : `<NEORYS_DATA_DIR>/country-packs`."""
    from app.config import get_settings

    return get_settings().data_dir / "country-packs"


GENERIC = "generic"
FILES = ("pack", "structure", "subjects", "grading", "calendar", "legal", "curriculum")


class CountryPackError(ValueError):
    pass


def _read(folder: Path, name: str, required: bool = True) -> Any:
    f = folder / f"{name}.yaml"
    if not f.exists():
        if required:
            raise CountryPackError(f"{folder.name} : fichier manquant {f.name}")
        return {}
    return yaml.safe_load(f.read_text(encoding="utf-8")) or {}


def load_folder(folder: Path) -> CountryPack:
    """Lit un dossier de pack pays ; lève CountryPackError avec la liste des problèmes."""
    data = {name: _read(folder, name) for name in FILES}
    data["manifest"] = data.pop("pack")
    data["settings"] = _read(folder, "settings", required=False)
    data["exams"] = _read(folder, "exams", required=False)
    try:
        pack = CountryPack.model_validate(data)
    except ValidationError as exc:
        errors = (f"{'.'.join(map(str, e['loc']))} : {e['msg']}" for e in exc.errors())
        raise CountryPackError("; ".join(errors)) from exc
    problems = check(pack)
    if problems:
        raise CountryPackError("; ".join(problems))
    return pack


def check(pack: CountryPack, chapters: dict[str, set[str]] | None = None) -> list[str]:
    """Cohérence interne ; avec `chapters` (pack chapitre → codes de compétences), vérifie aussi le programme."""
    from app.tenancy.settings import REGISTRY

    pb: list[str] = []
    levels = {lv.code for lv in pack.structure.levels}
    subjects = {s.code for s in pack.subjects.catalog}
    for lv, subs in pack.subjects.by_level.items():
        if lv not in levels:
            pb.append(f"subjects.by_level : niveau inconnu {lv}")
        pb += [f"subjects.by_level.{lv} : matière inconnue {s}" for s in subs if s not in subjects]
    seen = set()
    for e in pack.curriculum.expectations:
        if e.code in seen:
            pb.append(f"curriculum : attendu en double {e.code}")
        seen.add(e.code)
        if e.level not in levels:
            pb.append(f"curriculum.{e.code} : niveau inconnu {e.level}")
        if e.subject not in subjects:
            pb.append(f"curriculum.{e.code} : matière inconnue {e.subject}")
        for ref in e.covered_by if chapters is not None else []:
            if ref.pack not in chapters:
                pb.append(f"curriculum.{e.code} : pack chapitre inconnu {ref.pack}")
            elif ref.competency not in chapters[ref.pack]:
                pb.append(f"curriculum.{e.code} : compétence inconnue {ref.pack}/{ref.competency}")
    pb += [f"settings : réglage inconnu {k}" for k in pack.settings if k not in REGISTRY]
    exam_codes = {e.code for e in pack.exams.exams}
    for e in pack.exams.exams:
        if e.level not in levels:
            pb.append(f"exams.{e.code} : niveau inconnu {e.level}")
        pb += [f"exams.{e.code} : matière inconnue {s.subject}" for s in e.subjects if s.subject not in subjects]
    for src in pack.exams.sources:
        pb += [f"exams.sources.{src.code} : examen inconnu {x}" for x in src.exams if x not in exam_codes]
    if pack.grading.scale in ("points", "percent") and pack.grading.max is None:
        pb.append("grading.max : obligatoire pour ce barème")
    return pb


@lru_cache(maxsize=32)
def _load(code: str) -> CountryPack:
    folder = packs_root() / code
    if not folder.is_dir():
        raise CountryPackError(f"Pack pays introuvable : {code}")
    return load_folder(folder)


def get_pack(code: str | None) -> CountryPack:
    """Pack pays actif ; `None` ou vide : pack générique."""
    return _load((code or GENERIC).lower())


def available() -> list[str]:
    root = packs_root()
    return sorted(p.name for p in root.iterdir() if (p / "pack.yaml").exists()) if root.is_dir() else []


def derived_settings(pack: CountryPack) -> dict[str, Any]:
    """Réglages que le pack fournit à la cascade (entre la plateforme et le pays)."""
    by_level = pack.subjects.by_level
    all_subjects = [s.code for s in pack.subjects.catalog]
    out: dict[str, Any] = {
        "subjects.catalog": [s.model_dump() for s in pack.subjects.catalog],
        "levels.catalog": [{"code": lv.code, "label": lv.label, "cite": lv.cite,
                            "subjects": by_level.get(lv.code, all_subjects)} for lv in pack.structure.levels],
        "locales.available": pack.manifest.locales,
    }
    out.update(pack.settings)
    return out
