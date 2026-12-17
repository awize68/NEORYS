"""Moteur des chapitres de géométrie de construction (règle, compas, équerre). Les exercices de construction sont
vérifiés par app/figures (commun à tous les moteurs) ; ce moteur n'ajoute que les questions vrai/faux."""

from __future__ import annotations

from app.domain_engines.base import Analysis, DomainEngine, Response
from app.i18n.messages import tr
from app.packs.schema import Activity, Misconception


class GeometryConstructionEngine(DomainEngine):
    id = "geometry.construction"
    version = "0.1.0"

    def analyze(self, activity: Activity, response: Response, misconceptions: dict[str, Misconception]) -> Analysis:
        res = Analysis()
        if activity.type in ("verification", "true_false"):
            res.correct = res.core_correct = response.boolean == activity.expected.get("boolean")
            return res
        res.message, res.message_code = tr("engine.unsupported", engine=self.id, t=activity.type), "unsupported"
        return res

    def check_activity(self, activity: Activity) -> list[str]:
        if activity.type in ("verification", "true_false"):
            return [] if "boolean" in activity.expected else [f"{activity.id} : réponse vrai/faux manquante"]
        return [f"{activity.id} : type {activity.type} non pris en charge par {self.id}"]

    def check_misconception(self, misconception: Misconception) -> list[str]:
        bad = [d.type for d in misconception.detectors if d.type != "figure"]
        return [f"{misconception.id} : détecteur {t} inconnu de {self.id}" for t in bad]

    def is_solved_form(self, line: str) -> bool:
        return False
