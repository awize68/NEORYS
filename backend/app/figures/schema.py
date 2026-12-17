"""Format d'une figure dans un exercice (fenêtre « Figure », docs/19-figures.md).

Une figure est générique : elle peut accompagner n'importe quel exercice de n'importe quel chapitre, et n'apparaît
que si l'exercice la prévoit. Pour un exercice de construction (`type: construction`), la réponse de l'élève EST la
figure : elle est comparée à une construction de référence, rejouée par le serveur.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ObjKind = Literal[
    "point", "line", "segment", "ray", "circle", "polygon",
    "perpendicular", "parallel", "midpoint", "perpendicular_bisector", "intersection",
    "reflection", "rotation", "translation",
]

TOOLS = ("point", "segment", "line", "ray", "circle", "compass", "perpendicular", "parallel", "midpoint",
         "intersection", "polygon", "delete")


class FigObj(BaseModel):
    """Objet d'une figure, défini par une construction.

    point          at: [x, y]
    line|segment|ray through: [P, Q]              (identifiants ou coordonnées)
    circle         center: C ; through: P | radius: r | radius_of: [P, Q]  (report au compas)
    polygon        through: [P, Q, R, ...]
    perpendicular|parallel  to: L ; through: P     (droite)
    midpoint       of: [P, Q]
    perpendicular_bisector  of: [P, Q]             (médiatrice)
    intersection   of: [X, Y] ; other_than: P | index: 0|1
    reflection     of: P ; axis: L | center: C      (symétrie axiale ou centrale)
    rotation       of: P ; center: C ; angle: degrés
    translation    of: P ; vector: [A, B]
    """

    model_config = ConfigDict(extra="forbid")
    id: str
    kind: ObjKind
    at: list[float] | None = None
    through: Any = None
    center: Any = None
    radius: float | None = None
    radius_of: list[Any] | None = None
    to: str | None = None
    of: Any = None
    other_than: str | None = None
    index: int | None = None
    axis: str | None = None
    angle: float | None = None
    vector: list[Any] | None = None
    label: str | None = None
    """Nom affiché (A', (d)...). Par défaut l'identifiant pour un point, rien sinon."""
    say: str | None = None
    """Phrase de la construction montrée pas à pas (« Je trace la perpendiculaire à (d) passant par A. »)."""
    hidden: bool = False
    """Objet de calcul, jamais dessiné."""


class Board(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bbox: list[float] = Field(default_factory=lambda: [-1, 9, 11, -1], min_length=4, max_length=4)
    """[x_min, y_max, x_max, y_min], comme JSXGraph."""
    grid: bool = True
    axis: bool = False
    snap: float = 0.5
    """Pas de la grille d'aimantation des points libres (0 : pas d'aimantation)."""


class Mistake(BaseModel):
    """Erreur type reconnue sur une figure : un objet de l'élève coïncide avec (`same`) ou se trouve sur (`lies_on`) un
    objet d'une construction fautive connue."""

    model_config = ConfigDict(extra="forbid")
    misconception: str
    construction: list[FigObj] = Field(default_factory=list)
    match: str
    relation: Literal["same", "lies_on"] = "same"


class FigureSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    board: Board = Field(default_factory=Board)
    given: list[FigObj] = Field(default_factory=list)
    """Objets donnés par l'énoncé (fixes)."""
    tools: list[str] = Field(default_factory=lambda: ["point", "segment", "line", "circle", "perpendicular",
                                                      "intersection", "delete"])
    construction: list[FigObj] = Field(default_factory=list)
    """Construction de référence : vérifie la réponse, et se montre pas à pas (indice, solution)."""
    answer: list[str] = Field(default_factory=list)
    """Objets de la construction que la figure de l'élève doit contenir."""
    mistakes: list[Mistake] = Field(default_factory=list)
    tolerance: float = 0.05

    def public(self) -> dict[str, Any]:
        """Ce que reçoit l'élève : le plateau, les objets donnés (calculés), les outils. Jamais la construction."""
        from app.figures.geometry import evaluate, shape_out

        shapes = evaluate(self.given)
        return {"board": self.board.model_dump(), "tools": self.tools, "answer_count": len(self.answer),
                "given": [shape_out(o, shapes[o.id]) for o in self.given if not o.hidden]}
