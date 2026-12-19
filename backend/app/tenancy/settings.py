"""Réglages en cascade : plateforme → pack pays (ou générique) → pays → organisations (de la racine à la feuille)
→ établissement → classe.

Chaque niveau peut remplacer la valeur du niveau supérieur, sauf si celui-ci l'a verrouillée (`locked`).
Seules les clés déclarées dans `REGISTRY` sont acceptées : un réglage inconnu est une faute de frappe.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m


@dataclass(frozen=True)
class SettingDef:
    default: Any
    description: str


REGISTRY: dict[str, SettingDef] = {
    "locale.ui": SettingDef("fr", "Langue d'interface par défaut."),
    "locale.content": SettingDef("fr", "Langue de contenu par défaut des chapitres."),
    "locales.available": SettingDef(["fr", "en", "ar"],
                                    "Langues d'interface proposées (à restreindre par pays ou établissement)."),
    "ai.max_tier": SettingDef(3, "Palier d'IA le plus élevé autorisé : 0 sans modèle, 1 local, 2 régional, 3 API."),
    "auth.methods": SettingDef(["password", "oidc"], "Modes de connexion ouverts."),
    "sync.mode": SettingDef("online", "Synchronisation : online, scheduled ou manual."),
    "subjects.catalog": SettingDef([
        {"code": "mathematiques", "label": "Mathématiques"},
        {"code": "francais", "label": "Français"},
        {"code": "anglais", "label": "Anglais"},
        {"code": "sciences", "label": "Sciences"},
        {"code": "physique-chimie", "label": "Physique-chimie"},
        {"code": "svt", "label": "Sciences de la vie et de la Terre"},
        {"code": "histoire-geographie", "label": "Histoire-géographie"},
        {"code": "informatique", "label": "Informatique"},
    ], "Catalogue des matières (code, libellé) ; remplacé par le pack pays ou l'établissement."),
    "levels.catalog": SettingDef([], "Niveaux de l'établissement, dans l'ordre, avec leurs matières "
                                 "[{code, label, subjects}] ; une classe d'un niveau reçoit un dossier par matière."),
    "subjects.enabled": SettingDef(None, "Matières ouvertes (None : toutes celles du catalogue)."),
    "levels.enabled": SettingDef(None, "Niveaux ouverts (None : tous ceux du pack pays)."),
    "teacher_advice.threshold": SettingDef(0.4, "Part de la classe à partir de laquelle un conseil est proposé."),
    "teacher_advice.min_students": SettingDef(5, "Nombre minimal d'élèves concernés pour un conseil."),
    "notifications.quiet_hours": SettingDef(["20:00", "07:00"],
                                            "Heures calmes [début, fin], heure de l'établissement : aucun e-mail "
                                            "n'est envoyé aux familles entre ces heures, il part à la fin."),
    "notifications.rest_days": SettingDef([], "Jours de repos (1 = lundi … 7 = dimanche) : pas d'e-mail ces jours-là."),
    "grades.class_average": SettingDef(False, "Afficher la moyenne de la classe aux familles (tuile "
                                     "« Dernières notes », suivi de l'enfant). Désactivé par défaut."),
    "attendance.notify_parents": SettingDef(True, "Prévenir les parents d'une absence ou d'un retard dès l'appel "
                                          "(notification dans NEORYS et e-mail)."),
    "attendance.sms": SettingDef(False, "Envoyer aussi un SMS aux parents en cas d'absence (opérateur à configurer "
                                 "sur le serveur). Désactivé par défaut."),
    "grades.show_rank": SettingDef(False, "Afficher le rang de l'élève (désactivé : à décider avec l'établissement)."),
}


@dataclass(frozen=True)
class Resolved:
    key: str
    value: Any
    source: str
    """« default » ou « <scope_type>:<scope_key> » du niveau qui fournit la valeur."""
    locked_at: str | None = None


class SettingError(ValueError):
    pass


def chain(db: Session, institution_id: uuid.UUID | None = None, group_id: uuid.UUID | None = None,
          *, organization_id: uuid.UUID | None = None, country: str | None = None) -> list[tuple[str, str]]:
    """Niveaux de la cascade, du plus général au plus précis."""
    if group_id is not None and institution_id is None:
        institution_id = db.scalar(select(m.Group.institution_id).where(m.Group.id == group_id))
    if institution_id is not None:
        inst = db.get(m.Institution, institution_id)
        organization_id, country = inst.organization_id, inst.country
    orgs: list[uuid.UUID] = []
    oid = organization_id
    while oid is not None:
        org = db.get(m.Organization, oid)
        orgs.insert(0, org.id)
        country = country or org.country_code
        oid = org.parent_id
    levels = [("platform", ""), ("pack", _pack_code(db, country))]
    if country:
        levels.append(("country", country))
    levels += [("organization", str(o)) for o in orgs]
    if institution_id is not None:
        levels.append(("institution", str(institution_id)))
    if group_id is not None:
        levels.append(("group", str(group_id)))
    return levels


def _pack_code(db: Session, country: str | None) -> str:
    """Pack pays du pays (`country.pack_code`), sinon le pack générique."""
    from app.country_packs.loader import GENERIC

    code = db.scalar(select(m.Country.pack_code).where(m.Country.code == country)) if country else None
    return code or GENERIC


def _pack_values(code: str) -> dict[str, Any]:
    from app.country_packs.loader import CountryPackError, derived_settings, get_pack

    try:
        return derived_settings(get_pack(code))
    except CountryPackError:
        return {}  # pack absent ou invalide : la cascade continue sans lui (signalé par validate-country-pack)


def get_pack_ref(code: str) -> str:
    from app.country_packs.loader import get_pack

    return get_pack(code).ref


def resolve(db: Session, key: str, institution_id: uuid.UUID | None = None, group_id: uuid.UUID | None = None,
            **kw) -> Resolved:
    return resolve_all(db, institution_id, group_id, keys=[key], **kw)[key]


def resolve_all(db: Session, institution_id: uuid.UUID | None = None, group_id: uuid.UUID | None = None,
                keys: list[str] | None = None, **kw) -> dict[str, Resolved]:
    keys = keys or list(REGISTRY)
    for k in keys:
        if k not in REGISTRY:
            raise SettingError(f"Réglage inconnu : {k}")
    levels = chain(db, institution_id, group_id, **kw)
    rows = db.scalars(select(m.Setting).where(m.Setting.key.in_(keys)))
    by_level = {(r.scope_type, r.scope_key, r.key): r for r in rows}
    out = {}
    for k in keys:
        res = Resolved(k, REGISTRY[k].default, "default")
        for lvl in levels:
            if lvl[0] == "pack":
                values = _pack_values(lvl[1])
                if k in values:
                    pack = get_pack_ref(lvl[1])
                    res = Resolved(k, values[k], f"pack:{pack}")
                continue
            row = by_level.get((*lvl, k))
            if row is None:
                continue
            res = Resolved(k, row.value, f"{lvl[0]}:{lvl[1]}", f"{lvl[0]}:{lvl[1]}" if row.locked else None)
            if row.locked:
                break
        out[k] = res
    return out


def put(db: Session, scope_type: str, scope_key: str, key: str, value: Any, *, locked: bool = False,
        by: uuid.UUID | None = None) -> m.Setting:
    """Pose un réglage à un niveau. Refusé si un niveau supérieur l'a verrouillé."""
    if key not in REGISTRY:
        raise SettingError(f"Réglage inconnu : {key}")
    ctx = _context(scope_type, scope_key)
    above = chain(db, **ctx)[:-1] if ctx else []
    for lock in db.scalars(select(m.Setting).where(m.Setting.key == key, m.Setting.locked.is_(True))):
        if (lock.scope_type, lock.scope_key) in above:
            raise SettingError(f"Le réglage {key} est verrouillé au niveau {lock.scope_type}.")
    row = db.scalar(select(m.Setting).where(m.Setting.scope_type == scope_type, m.Setting.scope_key == scope_key,
                                            m.Setting.key == key))
    if row is None:
        row = m.Setting(scope_type=scope_type, scope_key=scope_key, key=key)
        db.add(row)
    row.value, row.locked, row.updated_by = value, locked, by
    db.flush()
    return row


def _context(scope_type: str, scope_key: str) -> dict[str, Any] | None:
    if scope_type == "platform":
        return None
    if scope_type == "country":
        return {"country": scope_key}
    if scope_type == "organization":
        return {"organization_id": uuid.UUID(scope_key)}
    if scope_type == "institution":
        return {"institution_id": uuid.UUID(scope_key)}
    if scope_type == "group":
        return {"group_id": uuid.UUID(scope_key)}
    raise SettingError(f"Niveau de réglage inconnu : {scope_type}")
