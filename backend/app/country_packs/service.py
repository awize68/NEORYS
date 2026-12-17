"""Usages des packs pays : validation complète, choix du pack d'un pays, correspondance chapitres ↔ programmes."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app import models as m
from app.country_packs.loader import CountryPackError, available, check, get_pack, load_folder
from app.country_packs.schema import CountryPack


@lru_cache(maxsize=1)
def chapter_competencies() -> dict[str, set[str]]:
    """Packs chapitres livrés (data/packs) → codes de leurs compétences."""
    from app.config import get_settings
    from app.packs.yaml_source import PackInvalid, read_pack_dir

    chapters_dir = get_settings().data_dir / "packs"
    out: dict[str, set[str]] = {}
    for d in sorted(chapters_dir.iterdir()) if chapters_dir.is_dir() else []:
        if (d / "pack.yaml").exists():
            try:
                p = read_pack_dir(d)
            except PackInvalid:
                continue
            out[p.manifest.id] = set(p.competencies)
    return out


def validate(path_or_code: str) -> tuple[CountryPack | None, list[str]]:
    """Pack valide et liste vide, ou None et les problèmes (format, cohérence, programme)."""
    folder = Path(path_or_code)
    try:
        pack = load_folder(folder) if folder.is_dir() else get_pack(path_or_code)
    except CountryPackError as exc:
        return None, str(exc).split("; ")
    problems = check(pack, chapter_competencies())
    return (None if problems else pack), problems


def assign(db: Session, country: str, code: str | None) -> m.Country:
    """Choisit le pack pays d'un pays (`None` : retour au pack générique). Le pack doit être valide."""
    row = db.get(m.Country, country.upper())
    if row is None:
        raise CountryPackError(f"Pays inconnu : {country}")
    if code:
        pack, problems = validate(code)
        if pack is None:
            raise CountryPackError("; ".join(problems))
        if pack.manifest.country and pack.manifest.country != row.code:
            raise CountryPackError(f"Le pack {pack.ref} est celui du pays {pack.manifest.country}")
        row.pack_code, row.pack_version = pack.manifest.code, pack.manifest.version
    else:
        row.pack_code, row.pack_version = None, None
    db.flush()
    return row


def summary(pack: CountryPack) -> dict[str, Any]:
    return {"code": pack.manifest.code, "version": pack.manifest.version, "ref": pack.ref,
            "name": pack.manifest.name, "country": pack.manifest.country, "locales": pack.manifest.locales,
            "institution_types": pack.manifest.institution_types,
            "levels": [lv.model_dump() for lv in pack.structure.levels],
            "subjects": [s.model_dump() for s in pack.subjects.catalog], "grading": pack.grading.model_dump(),
            "calendar": pack.calendar.model_dump(), "legal": pack.legal.model_dump(),
            "curriculum": {"name": pack.curriculum.name, "expectations": coverage(pack)}}


def coverage(pack: CountryPack) -> list[dict[str, Any]]:
    """Attendus du programme et chapitres qui les couvrent (un attendu sans chapitre reste à produire)."""
    chapters = chapter_competencies()
    out = []
    for e in pack.curriculum.expectations:
        refs = [r for r in e.covered_by if r.competency in chapters.get(r.pack, set())]
        out.append({"code": e.code, "level": e.level, "subject": e.subject, "label": e.label,
                    "covered": bool(refs), "chapters": sorted({r.pack for r in refs}),
                    "competencies": [f"{r.pack}/{r.competency}" for r in refs]})
    return out


def programmes_of_chapter(chapter: str) -> list[dict[str, Any]]:
    """Programmes (packs pays) dans lesquels un chapitre est utilisé, avec les attendus qu'il couvre."""
    out = []
    for code in available():
        pack = get_pack(code)
        hits = [e for e in coverage(pack) if chapter in e["chapters"]]
        if hits:
            out.append({"pack": pack.ref, "name": pack.manifest.name, "curriculum": pack.curriculum.name,
                        "levels": sorted({e["level"] for e in hits}),
                        "expectations": [{"code": e["code"], "label": e["label"]} for e in hits]})
    return out
