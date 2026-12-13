"""Registre des moteurs de domaine. Ajouter une discipline = enregistrer un nouveau moteur."""
from __future__ import annotations

from app.domain_engines.algebra_linear.engine import AlgebraLinearEngine
from app.domain_engines.base import Analysis, DomainEngine, Response

_ENGINES: dict[str, DomainEngine] = {e.id: e for e in [AlgebraLinearEngine()]}


def get_engine(engine_id: str) -> DomainEngine:
    try:
        return _ENGINES[engine_id]
    except KeyError as exc:
        raise LookupError(f"Moteur de domaine inconnu : {engine_id}") from exc


__all__ = ["Analysis", "DomainEngine", "Response", "get_engine"]
