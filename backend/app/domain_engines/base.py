"""Interface commune des moteurs de domaine.

Un moteur de domaine sait vérifier, de façon DÉTERMINISTE, les réponses d'une discipline
(algèbre, géométrie, physique...). Le cœur pédagogique ne connaît que cette interface
et le résultat `Analysis` : il ne lit jamais les champs `math` / `expected` d'une activité.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from app.packs.schema import Activity, Misconception


@dataclass
class Response:
    """Réponse brute d'un élève, telle que saisie (champ `LearningEvent`)."""

    steps: list[str] = field(default_factory=list)
    final_answer: str | None = None
    number_line: dict[str, Any] | None = None
    context_answer: Any = None
    boolean: bool | None = None
    fields: dict[str, Any] | None = None
    figure: dict[str, Any] | None = None
    """Figure de l'élève (fenêtre « Figure ») : {objects: [...]}, voir app/figures/geometry.read_student."""

    @classmethod
    def from_mapping(cls, d: dict[str, Any]) -> Response:
        return cls(
            steps=list(d.get("steps") or []),
            final_answer=d.get("final_answer"),
            number_line=d.get("number_line"),
            context_answer=d.get("context_answer"),
            boolean=d.get("boolean"),
            fields=d.get("fields"),
            figure=d.get("figure"),
        )


@dataclass
class Analysis:
    """Résultat de l'analyse d'une réponse : la seule chose que le cœur consomme."""

    correct: bool = False
    core_correct: bool = False
    """Le résultat mathématique est juste (indépendamment de la représentation ou du contexte)."""
    with_steps: bool = False
    rupture_line: int | None = None
    """Index (0 = 1re ligne) de la première ligne non équivalente à la précédente."""
    misconception: str | None = None
    detector: str | None = None
    line_results: list[bool] = field(default_factory=list)
    """Pour chaque ligne : True si elle a les mêmes solutions que la précédente (ou l'énoncé)."""
    line_solutions: list[str] = field(default_factory=list)
    """Ensemble des solutions de chaque ligne, pour l'affichage et l'explication."""
    expected_solution: str | None = None
    student_solution: str | None = None
    unreadable_line: int | None = None
    message: str | None = None
    message_code: str | None = None
    """Code stable du message (no_answer, unreadable_line, unreadable_answer, unsupported) ; le texte est traduit."""
    figure: dict[str, Any] | None = None
    """Exercice de construction : objets attendus trouvés, nombre, erreur type (app/figures/check.analyze)."""

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


class DomainEngine(ABC):
    """Moteur de domaine d'un chapitre. Les exercices de construction (fenêtre « Figure ») sont vérifiés par
    app/figures, quel que soit le moteur : `__init_subclass__` ajoute ce traitement à chaque moteur."""

    id: str
    version: str

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        for name, wrap in (("analyze", _figure_analyze), ("check_activity", _figure_check),
                           ("same_problem", _figure_same)):
            own = cls.__dict__.get(name)
            if own is not None and not getattr(own, "_figure_aware", False):
                setattr(cls, name, wrap(own))

    @abstractmethod
    def check_activity(self, activity: Activity) -> list[str]:
        """Vérifie la cohérence mathématique d'une activité du pack. Renvoie les erreurs."""

    @abstractmethod
    def check_misconception(self, misconception: Misconception) -> list[str]:
        """Vérifie que l'exemple d'une erreur type est reconnu par ses propres détecteurs."""

    @abstractmethod
    def analyze(
        self, activity: Activity, response: Response, misconceptions: dict[str, Misconception]
    ) -> Analysis:
        """Analyse une réponse d'élève de façon déterministe."""

    # ------------------------------------------------------------------ indices du tuteur
    def same_problem(self, a: Activity, b: Activity) -> bool:
        """Deux activités posent-elles le même problème (énoncés mathématiquement identiques) ?"""
        return a.math == b.math

    def is_solved_form(self, line: str) -> bool:
        """La ligne donne-t-elle directement les solutions (« x = 5 », « x > -3 ») ?"""
        return False

    def next_move(self, line: str) -> str | None:
        """Prochaine opération utile pour avancer à partir d'une ligne juste (code de `MOVES`), ou None."""
        return None

    def counter_check(self, prev_line: str, line: str) -> dict[str, Any] | None:
        """Contre-exemple calculé montrant qu'une ligne n'a pas les mêmes solutions que la précédente,
        choisi parmi les solutions de la ligne FAUSSE (jamais une solution de l'exercice)."""
        return None

    # ------------------------------------------------------------------ version légère (hors connexion, D27)
    light_version: str | None = None
    """Version du moteur léger exécuté dans le navigateur (frontend/src/offline/light.ts), None s'il n'existe pas."""

    def light_kit(self, activity: Activity, misconceptions: dict[str, Misconception]) -> dict[str, Any] | None:
        """Données dont le moteur léger a besoin pour corriger hors connexion une réponse FINALE : empreintes de
        la réponse attendue et des réponses typiques d'une erreur connue (jamais la réponse en clair). None si
        l'activité ne se corrige pas hors connexion : la correction est alors différée au retour du réseau."""
        return None

    def solution_check(self, activity: Activity) -> dict[str, Any] | None:
        """Contrôle d'une solution calculé par le moteur, à montrer sous un exemple résolu
        (substitution de la solution, valeur test...). None si le moteur ne sait pas le produire."""
        return None


# --------------------------------------------------------------------------- exercices de construction
def is_construction(activity: Activity) -> bool:
    return activity.type == "construction" and activity.figure is not None


def _figure_analyze(fn):
    def analyze(self, activity, response, misconceptions):
        if not is_construction(activity):
            return fn(self, activity, response, misconceptions)
        from app.figures.check import analyze as figure_analyze

        r = figure_analyze(activity.figure, response.figure)
        res = Analysis(correct=r["correct"], core_correct=r["correct"], with_steps=True, figure=r)
        if r["empty"]:
            res.message_code = "no_answer"
        elif r["misconception"] and r["misconception"] in misconceptions:
            res.misconception, res.detector = r["misconception"], "figure"
        return res

    analyze._figure_aware = True
    return analyze


def _figure_check(fn):
    def check_activity(self, activity):
        if activity.figure is None:
            return fn(self, activity)
        from app.figures.check import check_spec

        errors = check_spec(activity.figure, activity.id)
        if activity.type == "construction":
            if not activity.figure.answer:
                errors.append(f"{activity.id} : un exercice de construction doit nommer sa réponse (figure.answer)")
            return errors
        return errors + fn(self, activity)

    check_activity._figure_aware = True
    return check_activity


def _figure_same(fn):
    def same_problem(self, a, b):
        if a.figure is not None or b.figure is not None:
            if a.figure is None or b.figure is None:
                return False
            from app.figures.geometry import evaluate

            try:
                ga, gb = evaluate(a.figure.given), evaluate(b.figure.given)
            except Exception:  # noqa: BLE001 - figure mal rédigée : signalée par check_activity
                return False
            return a.statement == b.statement or sorted(map(repr, ga.values())) == sorted(map(repr, gb.values()))
        return fn(self, a, b)

    same_problem._figure_aware = True
    return same_problem


DomainEngine.same_problem = _figure_same(DomainEngine.same_problem)
