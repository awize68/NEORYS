"""Géométrie exacte (à la tolérance près) des figures : construction rejouée et comparaison avec la figure de
l'élève. Ne dépend d'aucun chapitre : c'est la règle et le compas, pas un moteur de domaine."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from app.figures.schema import FigObj

EPS = 1e-9


@dataclass(frozen=True)
class Point:
    x: float
    y: float


@dataclass(frozen=True)
class Straight:
    """Droite, segment ou demi-droite passant par a et b."""

    a: Point
    b: Point
    kind: str = "line"  # line | segment | ray

    @property
    def d(self) -> tuple[float, float]:
        dx, dy = self.b.x - self.a.x, self.b.y - self.a.y
        n = math.hypot(dx, dy) or 1.0
        return dx / n, dy / n


@dataclass(frozen=True)
class Circle:
    c: Point
    r: float


@dataclass(frozen=True)
class Polygon:
    points: tuple[Point, ...]


Shape = Point | Straight | Circle | Polygon


class FigureError(ValueError):
    pass


def dist(p: Point, q: Point) -> float:
    return math.hypot(p.x - q.x, p.y - q.y)


def dist_to_line(p: Point, s: Straight) -> float:
    dx, dy = s.d
    return abs((p.x - s.a.x) * dy - (p.y - s.a.y) * dx)


def _param(p: Point, s: Straight) -> float:
    dx, dy = s.d
    return (p.x - s.a.x) * dx + (p.y - s.a.y) * dy


def _within(p: Point, s: Straight, tol: float = 1e-7) -> bool:
    if s.kind == "line":
        return True
    t = _param(p, s)
    if t < -tol:
        return False
    return s.kind == "ray" or t <= dist(s.a, s.b) + tol


def reflect_axis(p: Point, s: Straight) -> Point:
    dx, dy = s.d
    t = (p.x - s.a.x) * dx + (p.y - s.a.y) * dy
    hx, hy = s.a.x + t * dx, s.a.y + t * dy
    return Point(2 * hx - p.x, 2 * hy - p.y)


def rotate(p: Point, c: Point, deg: float) -> Point:
    a = math.radians(deg)
    x, y = p.x - c.x, p.y - c.y
    return Point(c.x + x * math.cos(a) - y * math.sin(a), c.y + x * math.sin(a) + y * math.cos(a))


def intersections(u: Shape, v: Shape) -> list[Point]:
    if isinstance(u, Circle) and isinstance(v, Straight):
        u, v = v, u
    if isinstance(u, Straight) and isinstance(v, Straight):
        (ux, uy), (vx, vy) = u.d, v.d
        den = ux * vy - uy * vx
        if abs(den) < EPS:
            return []
        t = ((v.a.x - u.a.x) * vy - (v.a.y - u.a.y) * vx) / den
        p = Point(u.a.x + t * ux, u.a.y + t * uy)
        return [p] if _within(p, u) and _within(p, v) else []
    if isinstance(u, Straight) and isinstance(v, Circle):
        dx, dy = u.d
        fx, fy = u.a.x - v.c.x, u.a.y - v.c.y
        b = fx * dx + fy * dy
        c = fx * fx + fy * fy - v.r * v.r
        disc = b * b - c
        if disc < -EPS:
            return []
        ts = [-b] if abs(disc) < EPS else [-b - math.sqrt(disc), -b + math.sqrt(disc)]
        pts = [Point(u.a.x + t * dx, u.a.y + t * dy) for t in ts]
        return [p for p in pts if _within(p, u)]
    if isinstance(u, Circle) and isinstance(v, Circle):
        d = dist(u.c, v.c)
        if d < EPS or d > u.r + v.r + EPS or d < abs(u.r - v.r) - EPS:
            return []
        a = (u.r ** 2 - v.r ** 2 + d ** 2) / (2 * d)
        h = math.sqrt(max(u.r ** 2 - a ** 2, 0))
        mx, my = u.c.x + a * (v.c.x - u.c.x) / d, u.c.y + a * (v.c.y - u.c.y) / d
        if h < EPS:
            return [Point(mx, my)]
        ox, oy = h * (v.c.y - u.c.y) / d, -h * (v.c.x - u.c.x) / d
        return [Point(mx + ox, my + oy), Point(mx - ox, my - oy)]
    raise FigureError("intersection : il faut deux droites, segments ou cercles")


# --------------------------------------------------------------------------- construction rejouée
def evaluate(objs: list[FigObj], env: dict[str, Shape] | None = None) -> dict[str, Shape]:
    """Rejoue une construction dans l'ordre ; chaque objet peut utiliser les précédents (et ceux de `env`)."""
    env = dict(env or {})

    def pt(ref: Any) -> Point:
        if isinstance(ref, (list, tuple)) and len(ref) == 2 and all(isinstance(v, (int, float)) for v in ref):
            return Point(float(ref[0]), float(ref[1]))
        s = env.get(str(ref))
        if not isinstance(s, Point):
            raise FigureError(f"point attendu : {ref}")
        return s

    def straight(ref: Any) -> Straight:
        s = env.get(str(ref))
        if not isinstance(s, Straight):
            raise FigureError(f"droite attendue : {ref}")
        return s

    def two(ref: Any) -> tuple[Point, Point]:
        if not isinstance(ref, (list, tuple)) or len(ref) != 2:
            raise FigureError(f"deux points attendus : {ref}")
        return pt(ref[0]), pt(ref[1])

    for o in objs:
        k = o.kind
        if k == "point":
            if o.at is None:
                raise FigureError(f"{o.id} : coordonnées manquantes")
            s: Shape = pt(o.at)
        elif k in ("line", "segment", "ray"):
            a, b = two(o.through)
            if dist(a, b) < EPS:
                raise FigureError(f"{o.id} : deux points confondus")
            s = Straight(a, b, k)
        elif k == "polygon":
            s = Polygon(tuple(pt(r) for r in (o.through or [])))
        elif k == "circle":
            c = pt(o.center)
            if o.through is not None:
                r = dist(c, pt(o.through))
            elif o.radius is not None:
                r = float(o.radius)
            elif o.radius_of is not None:
                r = dist(*two(o.radius_of))
            else:
                raise FigureError(f"{o.id} : rayon manquant")
            s = Circle(c, r)
        elif k in ("perpendicular", "parallel"):
            line, p = straight(o.to), pt(o.through)
            dx, dy = line.d
            if k == "perpendicular":
                dx, dy = -dy, dx
            s = Straight(p, Point(p.x + dx, p.y + dy))
        elif k == "midpoint":
            a, b = two(o.of)
            s = Point((a.x + b.x) / 2, (a.y + b.y) / 2)
        elif k == "perpendicular_bisector":
            a, b = two(o.of)
            m = Point((a.x + b.x) / 2, (a.y + b.y) / 2)
            s = Straight(m, Point(m.x - (b.y - a.y), m.y + (b.x - a.x)))
        elif k == "intersection":
            if not isinstance(o.of, (list, tuple)) or len(o.of) != 2:
                raise FigureError(f"{o.id} : deux objets attendus")
            pts = intersections(env[str(o.of[0])], env[str(o.of[1])])
            if o.other_than is not None:
                away = pt(o.other_than)
                pts = [p for p in pts if dist(p, away) > 1e-6]
            pts.sort(key=lambda p: (round(p.x, 9), round(p.y, 9)))
            i = o.index or 0
            if i >= len(pts):
                raise FigureError(f"{o.id} : pas d'intersection")
            s = pts[i]
        elif k == "reflection":
            p = pt(o.of)
            if o.axis is not None:
                s = reflect_axis(p, straight(o.axis))
            else:
                s = rotate(p, pt(o.center), 180)
        elif k == "rotation":
            s = rotate(pt(o.of), pt(o.center), float(o.angle or 0))
        elif k == "translation":
            a, b = two(o.vector)
            p = pt(o.of)
            s = Point(p.x + b.x - a.x, p.y + b.y - a.y)
        else:  # pragma: no cover - schéma
            raise FigureError(f"{o.id} : type inconnu {k}")
        env[o.id] = s
    return env


def _r(v: float) -> float:
    return round(v, 4)


def shape_out(o: FigObj | None, s: Shape, oid: str | None = None) -> dict[str, Any]:
    """Objet calculé, prêt à dessiner (frontend/src/figures)."""
    out: dict[str, Any] = {"id": oid or (o.id if o else ""), "label": (o.label if o else None)}
    if isinstance(s, Point):
        if o is not None and o.label is None:
            out["label"] = o.id
        return out | {"kind": "point", "x": _r(s.x), "y": _r(s.y)}
    if isinstance(s, Straight):
        return out | {"kind": s.kind, "p": [_r(s.a.x), _r(s.a.y)], "q": [_r(s.b.x), _r(s.b.y)]}
    if isinstance(s, Circle):
        return out | {"kind": "circle", "c": [_r(s.c.x), _r(s.c.y)], "r": _r(s.r)}
    return out | {"kind": "polygon", "points": [[_r(p.x), _r(p.y)] for p in s.points]}


# --------------------------------------------------------------------------- figure de l'élève
def read_student(figure: dict[str, Any] | None) -> list[Shape]:
    """Objets dessinés par l'élève : {objects: [{kind: point, x, y} | {kind: line|segment|ray, p, q} |
    {kind: circle, c, r} | {kind: polygon, points}]}. Un objet illisible est ignoré."""
    out: list[Shape] = []
    for o in (figure or {}).get("objects", [])[:400]:
        try:
            k = o.get("kind")
            if k == "point":
                out.append(Point(float(o["x"]), float(o["y"])))
            elif k in ("line", "segment", "ray"):
                a, b = Point(*map(float, o["p"])), Point(*map(float, o["q"]))
                if dist(a, b) > EPS:
                    out.append(Straight(a, b, k))
            elif k == "circle":
                out.append(Circle(Point(*map(float, o["c"])), float(o["r"])))
            elif k == "polygon":
                out.append(Polygon(tuple(Point(*map(float, p)) for p in o["points"])))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def same(u: Shape, v: Shape, tol: float) -> bool:
    """La figure de l'élève `u` contient-elle l'objet attendu `v` ?"""
    if isinstance(v, Point):
        return isinstance(u, Point) and dist(u, v) <= tol
    if isinstance(v, Circle):
        return isinstance(u, Circle) and dist(u.c, v.c) <= tol and abs(u.r - v.r) <= tol
    if isinstance(v, Polygon):
        if not isinstance(u, Polygon) or len(u.points) != len(v.points):
            return False
        return all(any(dist(p, q) <= tol for q in u.points) for p in v.points)
    if isinstance(v, Straight) and isinstance(u, Straight):
        if v.kind == "segment":
            return u.kind == "segment" and ((dist(u.a, v.a) <= tol and dist(u.b, v.b) <= tol)
                                            or (dist(u.a, v.b) <= tol and dist(u.b, v.a) <= tol))
        if v.kind == "ray":
            return u.kind == "ray" and dist(u.a, v.a) <= tol and dist_to_line(u.b, v) <= tol and _param(u.b, v) > 0
        # droite attendue : tout tracé droit posé dessus convient (droite, ou segment / demi-droite assez long)
        return dist_to_line(u.a, v) <= tol and dist_to_line(u.b, v) <= tol
    return False


def on(u: Shape, v: Shape, tol: float) -> bool:
    if not isinstance(u, Point):
        return False
    if isinstance(v, Straight):
        return dist_to_line(u, v) <= tol and _within(u, v, tol)
    if isinstance(v, Circle):
        return abs(dist(u, v.c) - v.r) <= tol
    return isinstance(v, Point) and dist(u, v) <= tol
