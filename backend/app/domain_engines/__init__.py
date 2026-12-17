"""Registre des moteurs de domaine. Ajouter une discipline = enregistrer un nouveau moteur."""
from __future__ import annotations

from app.domain_engines.algebra_linear.engine import AlgebraLinearEngine
from app.domain_engines.base import Analysis, DomainEngine, Response
from app.domain_engines.geometry_construction import GeometryConstructionEngine

_ENGINES: dict[str, DomainEngine] = {e.id: e for e in [AlgebraLinearEngine(), GeometryConstructionEngine()]}


def get_engine(engine_id: str) -> DomainEngine:
    try:
        return _ENGINES[engine_id]
    except KeyError as exc:
        raise LookupError(f"Moteur de domaine inconnu : {engine_id}") from exc


def engine_for(pack) -> DomainEngine:
    """Moteur d'un chapitre, avec la langue des nombres du chapitre (virgule ou point décimal)."""
    from app.i18n.numbers import use_locale

    use_locale(pack.manifest.locale)
    return get_engine(pack.manifest.domain_engine.id)


__all__ = ["Analysis", "DomainEngine", "Response", "engine_for", "get_engine"]
