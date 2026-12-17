"""Moteur de domaine `algebra.linear_1var` : équations et inéquations du premier degré.

Principe du diagnostic (décision D7) :
  1. chaque ligne de l'élève est convertie en relation SymPy et résolue sur R ;
  2. on repère la première ligne dont l'ensemble des solutions diffère de la précédente
     (rupture d'équivalence) ;
  3. on applique à la ligne précédente les transformations FAUTIVES cataloguées par les
     détecteurs des erreurs types ; si l'une reproduit l'ensemble de solutions de la ligne
     de l'élève, l'erreur type est reconnue.

Aucun appel au LLM ici : tout est calculé et reproductible.
Porté depuis le prototype tools/validate_pack.py.
"""
from __future__ import annotations

import hashlib
import math
import secrets
from typing import Any

from sympy import Add, Eq, FiniteSet, Interval, Mul, Rational, S, Symbol, expand, oo, solveset, sympify
from sympy.core.relational import Ge, Gt, Le, Lt
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

from app.domain_engines.base import Analysis, DomainEngine, Response
from app.i18n.messages import tr
from app.i18n.numbers import to_machine
from app.packs.schema import Activity, Misconception

X = Symbol("x", real=True)
LOCALS = {"x": X, "oo": oo}
OPS = ["<=", ">=", "<", ">", "="]
REL = {"<": Lt, ">": Gt, "<=": Le, ">=": Ge}
SOLVABLE_TYPES = ("equation", "inequation", "problem", "number_line")
TRANSFORMS = standard_transformations + (implicit_multiplication_application, convert_xor)

# Saisie libre d'un élève : on accepte ≤, ≥, ⩽, ⩾, ×, ÷, −. Les nombres (virgule ou point décimal, chiffres
# de toute écriture, séparateurs de milliers) sont lus selon la langue du chapitre : app/i18n/numbers.py.
_NORMALIZE = {
    "≤": "<=", "⩽": "<=", "≥": ">=", "⩾": ">=", "×": "*", "÷": "/", "−": "-", "–": "-", ",": ".",
    "==": "=",
}


class UnreadableLine(ValueError):
    pass


def normalize(s: str) -> str:
    s = to_machine(str(s).strip())
    for a, b in _NORMALIZE.items():
        s = s.replace(a, b)
    return s


def parse(s: str, evaluate: bool = True):
    try:
        return parse_expr(normalize(s), local_dict=LOCALS, transformations=TRANSFORMS, evaluate=evaluate)
    except Exception as exc:  # noqa: BLE001 - toute erreur de lecture devient UnreadableLine
        raise UnreadableLine(s) from exc


def parse_rel(s: str, evaluate: bool = True):
    s = normalize(s)
    for op in OPS:
        if op in s:
            left, right = s.split(op, 1)
            return parse(left, evaluate), op, parse(right, evaluate)
    return None


def solset(rel):
    lhs, op, rhs = rel
    if op == "=":
        return solveset(Eq(lhs, rhs), X, S.Reals)
    return solveset(REL[op](lhs, rhs), X, S.Reals)


def answer_set(ans: Any):
    """Réponse (relation « x > -3 » ou valeur « 5 ») -> ensemble de solutions."""
    rel = parse_rel(str(ans))
    if rel is None:
        return FiniteSet(parse(str(ans)))
    return solset(rel)


def number_line_set(nl: dict[str, Any]):
    """Représentation sur la droite graduée -> ensemble.
    nl = {bound: borne, closed: borne incluse ?, side: right|left (côté des solutions)}."""
    b = parse(str(nl["bound"]))
    if nl["side"] == "right":
        return Interval(b, oo, left_open=not nl["closed"])
    return Interval(-oo, b, right_open=not nl["closed"])


def show(sset) -> str:
    """Affichage lisible d'un ensemble de solutions (niveau 3e : pas de notation d'intervalle)."""
    if isinstance(sset, FiniteSet):
        return "x = " + ", ".join(str(v) for v in sset) if len(sset) else tr("engine.noSolution")
    if isinstance(sset, Interval):
        if sset.sup == oo and sset.inf == -oo:
            return tr("engine.anyNumber")
        if sset.sup == oo:
            return f"x {'>' if sset.left_open else '≥'} {sset.inf}"
        if sset.inf == -oo:
            return f"x {'<' if sset.right_open else '≤'} {sset.sup}"
    if sset == S.EmptySet:
        return tr("engine.noSolution")
    if sset == S.Reals:
        return tr("engine.anyNumber")
    return str(sset)


def linear_form(rel):
    """a*x + k (op) 0  ->  (a, op, c) avec a*x (op) c."""
    lhs, op, rhs = rel
    d = expand(lhs - rhs)
    return d.coeff(X, 1), op, -d.subs(X, 0)


def partial_distribution(expr):
    """k*(u + v) -> k*u + v  (développement partiel), sur un arbre non évalué."""
    if isinstance(expr, Mul):
        adds = [a for a in expr.args if isinstance(a, Add)]
        if adds:
            add = adds[0]
            k = Mul(*[a for a in expr.args if a is not add])
            first, *rest = add.args
            return k * first + Add(*rest)
    if expr.args:
        return expr.func(*[partial_distribution(a) for a in expr.args])
    return expr


def mutations(name: str, prev_text: str) -> list[tuple]:
    """Transformations FAUTIVES connues appliquées à une ligne (relation)."""
    rel = parse_rel(prev_text)
    if rel is None:
        return []
    lhs, op, rhs = rel
    a, _, c = linear_form(rel)
    out: list[tuple] = []
    if name == "move_term_keep_sign":
        lt, rt = list(expand(lhs).as_ordered_terms()), list(expand(rhs).as_ordered_terms())
        if len(lt) > 1:
            out += [(lhs - t, op, rhs + t) for t in lt]
        if len(rt) > 1:
            out += [(lhs + t, op, rhs - t) for t in rt]
    elif name == "divide_negative_keep_direction" and op != "=" and a < 0:
        out.append((X, op, c / a))
    elif name == "subtract_coefficient" and op == "=" and a not in (0, 1):
        out.append((X, op, c - a))
    elif name == "divide_drop_sign" and op == "=" and a < 0:
        out.append((X, op, -c / a))
    elif name == "invert_quotient" and op == "=" and c != 0 and a not in (0, 1):
        out.append((X, op, a / c))
    elif name == "partial_distribution":
        l2, o2, r2 = parse_rel(prev_text, evaluate=False)
        m = (partial_distribution(l2), o2, partial_distribution(r2))
        out.append(tuple(sympify(v) if i != 1 else v for i, v in enumerate(m)))
    return out


def integer_answer(sset, rule: str) -> int:
    if rule == "max_integer":
        sup = sset.sup
        v = math.floor(sup)
        return v - 1 if (v == sup and sup not in sset) else v
    if rule == "min_integer":
        inf = sset.inf
        v = math.ceil(inf)
        return v + 1 if (v == inf and inf not in sset) else v
    raise ValueError(rule)


def _same(a: Any, b: Any) -> bool:
    """Compare deux saisies de formulaire, en mathématiques si possible."""
    sa, sb = str(a).replace(" ", ""), str(b).replace(" ", "")
    if sa == sb:
        return True
    try:
        return expand(parse(sa) - parse(sb)) == 0
    except UnreadableLine:
        return False


class AlgebraLinearEngine(DomainEngine):
    id = "algebra.linear_1var"
    version = "0.1.0"

    # ------------------------------------------------------------------ détecteurs
    @staticmethod
    def _detectors(misconceptions: dict[str, Misconception], dtype: str):
        for m in misconceptions.values():
            for d in m.detectors:
                if d.type == dtype:
                    yield m, d

    def _detect_step(self, miscs, prev_text: str, cur_set):
        for m, d in self._detectors(miscs, "step_mutation"):
            for cand in mutations(d.mutation, prev_text):
                if solset(cand) == cur_set:
                    return m.id, "step_mutation"
        return None, None

    def _detect_signature(self, miscs, statement: str, ans_set):
        for m, d in self._detectors(miscs, "answer_signature"):
            for cand in mutations(d.mutation, statement):
                if solset(cand) == ans_set:
                    return m.id, "answer_signature"
        return None, None

    def _detector_for_rule(self, miscs, dtype: str, rule: str) -> str | None:
        for m, d in self._detectors(miscs, dtype):
            if d.rule == rule:
                return m.id
        return None

    # ------------------------------------------------------------------ analyse
    def analyze(self, activity: Activity, response: Response, misconceptions) -> Analysis:
        t = activity.type
        res = Analysis(with_steps=bool(response.steps))
        exp = activity.expected
        if t in SOLVABLE_TYPES:
            target = solset(parse_rel(activity.math["relation"]))
            res.expected_solution = show(target)
            if response.steps:
                lines = response.steps
                sets = []
                for i, line in enumerate(lines):
                    try:
                        rel = parse_rel(line)
                        if rel is None:
                            raise UnreadableLine(line)
                        sets.append(solset(rel))
                    except UnreadableLine:
                        res.unreadable_line = i
                        res.message_code = "unreadable_line"
                        res.message = tr("engine.unreadableLine", n=i + 1, line=line)
                        res.line_results = [True] * i + [False]
                        res.line_solutions = [show(s) for s in sets] + ["?"]
                        return res
                res.line_solutions = [show(s) for s in sets]
                # la 1re ligne est comparée à l'énoncé, les suivantes à la ligne précédente
                res.line_results = [sets[0] == target] + [sets[i] == sets[i - 1] for i in range(1, len(sets))]
                if sets[0] != target:
                    res.rupture_line = 0
                    res.misconception, res.detector = self._detect_step(
                        misconceptions, activity.math["relation"], sets[0])
                for i in range(1, len(lines)):
                    if res.rupture_line is not None:
                        break
                    if sets[i] != sets[i - 1]:
                        res.rupture_line = i
                        res.misconception, res.detector = self._detect_step(misconceptions, lines[i - 1], sets[i])
                final = sets[-1]
            elif response.final_answer is not None:
                try:
                    final = answer_set(response.final_answer)
                except UnreadableLine:
                    res.message_code = "unreadable_answer"
                    res.message = tr("engine.unreadableAnswer", a=response.final_answer)
                    return res
                if final != target:
                    res.misconception, res.detector = self._detect_signature(
                        misconceptions, activity.math["relation"], final)
            else:
                res.message, res.message_code = tr("engine.noAnswer"), "no_answer"
                return res
            res.student_solution = show(final)
            res.core_correct = final == target
            ok = res.core_correct
            # Représentation : la droite graduée saisie est comparée à la réponse de l'élève lui-même.
            if response.number_line:
                drawn = number_line_set(response.number_line)
                if drawn != final:
                    ok = False
                    same_bound_and_side = drawn.inf == final.inf and drawn.sup == final.sup
                    if same_bound_and_side and res.misconception is None:
                        mid = self._detector_for_rule(misconceptions, "notation", "number_line_bound_flip")
                        if mid:
                            res.misconception, res.detector = mid, "notation"
            # Contexte : une réponse entière est attendue.
            if "context_answer" in exp and res.core_correct:
                if response.context_answer != exp["context_answer"]:
                    ok = False
                    if res.misconception is None:
                        mid = self._detector_for_rule(misconceptions, "context", "integer_answer_expected")
                        if mid:
                            res.misconception, res.detector = mid, "context"
            res.correct = ok
        elif t in ("verification", "true_false"):
            res.correct = res.core_correct = response.boolean == exp.get("boolean")
        elif t == "identification":
            expected_fields = exp.get("fields", {})
            got = response.fields or {}
            res.correct = res.core_correct = all(_same(got.get(k, ""), v) for k, v in expected_fields.items())
        else:
            res.message, res.message_code = tr("engine.unsupported", engine=self.id, t=t), "unsupported"
        return res

    # ------------------------------------------------------------------ contrôle du pack
    def check_activity(self, it: Activity) -> list[str]:
        errs: list[str] = []
        try:
            rel = parse_rel(it.math["relation"])
            target = solset(rel)
            exp = it.expected
            if it.type in SOLVABLE_TYPES:
                if answer_set(exp["solution"]) != target:
                    errs.append(f"{it.id} : solution attendue {exp['solution']} ≠ {target}")
                ws = it.worked_solution
                if ws:
                    if solset(parse_rel(ws[0])) != target:
                        errs.append(f"{it.id} : 1re ligne du corrigé différente de l'énoncé")
                    for i in range(1, len(ws)):
                        if solset(parse_rel(ws[i])) != solset(parse_rel(ws[i - 1])):
                            errs.append(f"{it.id} : corrigé non équivalent ligne {i} ({ws[i]})")
                if "number_line" in exp and number_line_set(exp["number_line"]) != target:
                    errs.append(f"{it.id} : droite graduée {exp['number_line']} ≠ {target}")
                if "context_answer" in exp and integer_answer(target, exp["context_rule"]) != exp["context_answer"]:
                    errs.append(f"{it.id} : réponse de contexte {exp['context_answer']} incorrecte")
            elif it.type == "verification":
                if (parse(it.math["candidate"]) in target) != exp["boolean"]:
                    errs.append(f"{it.id} : la vérification devrait donner {not exp['boolean']}")
            elif it.type == "true_false":
                if (answer_set(it.math["claim"]) == target) != exp["boolean"]:
                    errs.append(f"{it.id} : l'affirmation est {not exp['boolean']}")
            elif it.type == "identification":
                f = exp["fields"]
                lhs, _, rhs = rel
                if "left_member" in f and expand(parse(f["left_member"]) - lhs) != 0:
                    errs.append(f"{it.id} : premier membre incorrect")
                if "right_member" in f and expand(parse(f["right_member"]) - rhs) != 0:
                    errs.append(f"{it.id} : second membre incorrect")
                if "left_coefficient" in f and expand(lhs).coeff(X, 1) != parse(f["left_coefficient"]):
                    errs.append(f"{it.id} : coefficient incorrect")
        except (UnreadableLine, KeyError, TypeError) as exc:
            errs.append(f"{it.id} : données mathématiques illisibles ({exc!r})")
        return errs

    def check_misconception(self, m: Misconception) -> list[str]:
        errs = []
        for d in m.detectors:
            if d.type in ("step_mutation", "answer_signature"):
                target = answer_set(m.example["to"])
                if not any(solset(c) == target for c in mutations(d.mutation, m.example["from"])):
                    errs.append(f"{m.id} : l'exemple n'est pas reconnu par {d.mutation}")
        return errs

    # ------------------------------------------------------------------ indices du tuteur
    def same_problem(self, a: Activity, b: Activity) -> bool:
        """Même énoncé, à l'écriture près (membres développés égaux, éventuellement échangés)."""
        try:
            ra, rb = parse_rel(a.math["relation"]), parse_rel(b.math["relation"])
        except (UnreadableLine, KeyError, TypeError):
            return False
        if ra is None or rb is None:
            return False
        flip = {"<": ">", ">": "<", "<=": ">=", ">=": "<=", "=": "="}
        la, oa, rha = ra
        lb, ob, rhb = rb
        same = oa == ob and expand(la - lb) == 0 and expand(rha - rhb) == 0
        swapped = oa == flip[ob] and expand(la - rhb) == 0 and expand(rha - lb) == 0
        return same or swapped

    def is_solved_form(self, line: str) -> bool:
        try:
            rel = parse_rel(line)
        except UnreadableLine:
            return False
        if rel is None:
            return False
        lhs, _, rhs = rel
        return (lhs == X and not rhs.has(X)) or (rhs == X and not lhs.has(X))

    def next_move(self, line: str) -> str | None:
        """Codes : expand, gather_x, remove_constant, divide, divide_negative (inéquation)."""
        try:
            raw = parse_rel(line, evaluate=False)
            rel = parse_rel(line)
        except UnreadableLine:
            return None
        if rel is None or raw is None:
            return None
        if _has_distributable(raw[0]) or _has_distributable(raw[2]):
            return "expand"
        lhs, op, rhs = (expand(rel[0]), rel[1], expand(rel[2]))
        al, ar = lhs.coeff(X, 1), rhs.coeff(X, 1)
        if al == 0 and ar == 0:
            return None
        if al != 0 and ar != 0:
            return "gather_x"
        side, coef = (lhs, al) if al != 0 else (rhs, ar)
        if side.subs(X, 0) != 0:
            return "remove_constant"
        if coef != 1:
            return "divide_negative" if op != "=" and coef < 0 else "divide"
        return None

    def counter_check(self, prev_line: str, line: str) -> dict[str, Any] | None:
        try:
            prev_rel, cur_rel = parse_rel(prev_line), parse_rel(line)
            if prev_rel is None or cur_rel is None:
                return None
            diff = solset(cur_rel) - solset(prev_rel)
        except UnreadableLine:
            return None
        value = None
        if isinstance(diff, FiniteSet) and len(diff):
            value = sorted(diff, key=lambda v: (abs(v), v))[0]
        elif diff != S.EmptySet:
            value = next((S(v) for k in range(0, 101) for v in (k, -k)
                          if S(v) in diff and S(v) not in diff.boundary), None)
        if value is None:
            return None
        out = []
        for text, (lhs, op, rhs) in ((prev_line, prev_rel), (line, cur_rel)):
            lv, rv = lhs.subs(X, value), rhs.subs(X, value)
            holds = bool(Eq(lv, rv)) if op == "=" else bool(REL[op](lv, rv))
            out.append({"text": text, "left": str(lv), "op": op, "right": str(rv), "holds": holds})
        return {"value": str(value), "lines": out}

    # ------------------------------------------------------------------ version légère (hors connexion)
    light_version = "1"

    def light_kit(self, activity: Activity, misconceptions: dict[str, Misconception]) -> dict[str, Any] | None:
        """Équation ou inéquation du premier degré : la réponse finale est ramenée à une forme canonique
        (« eq:5/1 », « gt:-3/1 », « none »...), identique dans frontend/src/offline/light.ts. Le téléphone ne
        reçoit que des empreintes salées de ces formes."""
        t = activity.type
        salt = secrets.token_hex(6)
        if t in ("verification", "true_false") and "boolean" in activity.expected:
            return {"kind": "boolean", "salt": salt,
                    "answer": light_hash(salt, str(bool(activity.expected["boolean"])).lower())}
        if t not in SOLVABLE_TYPES:
            return None
        try:
            target = solset(parse_rel(activity.math["relation"]))
        except (UnreadableLine, KeyError, TypeError):
            return None
        key = solution_key(target)
        if key is None:
            return None
        signatures: dict[str, str] = {}
        samples: dict[str, str] = {}  # réponse typique de chaque erreur, pour préparer ses indices (jamais envoyée)
        for m, d in self._detectors(misconceptions, "answer_signature"):
            for cand in mutations(d.mutation, activity.math["relation"]):
                cset = solset(cand)
                k = solution_key(cset)
                if k and k != key:
                    signatures.setdefault(light_hash(salt, k), m.id)
                    samples.setdefault(m.id, show(cset))
        # Réponse fausse « quelconque » (ni juste ni typique d'une erreur connue), pour l'échelle d'indices générale.
        taken = {key} | {solution_key(answer_set(a)) for a in samples.values() if a}
        for shift in (7, 11, 13, 17, 101):
            if isinstance(target, FiniteSet) and len(target) == 1:
                wrong = FiniteSet(next(iter(target)) + shift)
            elif isinstance(target, Interval) and target.sup == oo and target.inf != -oo:
                wrong = Interval(target.inf + shift, oo, left_open=target.left_open)
            elif isinstance(target, Interval) and target.inf == -oo and target.sup != oo:
                wrong = Interval(-oo, target.sup + shift, right_open=target.right_open)
            else:
                wrong = FiniteSet(shift)
            if solution_key(wrong) not in taken:
                samples["_wrong"] = show(wrong)
                break
        kit: dict[str, Any] = {"kind": "solution_set", "salt": salt, "answer": light_hash(salt, key),
                               "signatures": signatures, "_samples": samples,
                               "number_line_flip": self._detector_for_rule(misconceptions, "notation",
                                                                           "number_line_bound_flip")}
        if "context_answer" in activity.expected:
            kit["context"] = light_hash(salt, str(activity.expected["context_answer"]))
            kit["context_misconception"] = self._detector_for_rule(misconceptions, "context",
                                                                   "integer_answer_expected")
        return kit

    # ------------------------------------------------------------------ contrôle affiché sous un exemple résolu
    def solution_check(self, activity: Activity) -> dict[str, Any] | None:
        """Équation : on remplace x par la solution dans chaque membre. Inéquation : on teste une valeur
        entière simple parmi les solutions. Tous les nombres affichés sont calculés par SymPy."""
        try:
            rel_text = normalize(activity.math["relation"])
            rel = parse_rel(rel_text)
            if rel is None or activity.type not in SOLVABLE_TYPES:
                return None
            target = solset(rel)
            _, op, _ = rel
            left_text, right_text = (t.strip() for t in rel_text.split(op, 1))
            if op == "=":
                if not (isinstance(target, FiniteSet) and len(target) == 1):
                    return None
                value = next(iter(target))
                kind = "substitution"
            else:
                value = next((S(v) for k in range(0, 101) for v in (k, -k)
                              if S(v) in target and S(v) not in target.boundary), None)
                if value is None:
                    return None
                kind = "test_value"
            left, right = _substitute(left_text, value), _substitute(right_text, value)
            lv, rv = parse(left), parse(right)
            holds = bool(Eq(lv, rv)) if op == "=" else bool(REL[op](lv, rv))
            if not holds:  # impossible si l'ensemble des solutions est juste : on n'affiche rien
                return None
            return {"kind": kind, "value": str(value), "left": left, "left_value": str(lv), "right": right,
                    "right_value": str(rv), "op": op, "solution": show(target)}
        except (UnreadableLine, KeyError, TypeError, ValueError):
            return None


def light_hash(salt: str, key: str) -> str:
    """Empreinte d'une forme canonique, calculée de la même façon par le moteur léger (SHA-256, 16 caractères)."""
    return hashlib.sha256(f"{salt}|{key}".encode()).hexdigest()[:16]


def solution_key(sset) -> str | None:
    """Forme canonique d'un ensemble de solutions, lisible par le moteur léger ; None s'il ne sait pas la lire
    (valeur non rationnelle, ensemble à plusieurs morceaux)."""

    def num(v) -> str | None:
        v = S(v)
        if v.is_Float:  # 1.5 saisi par l'élève -> 3/2, comme le moteur léger
            v = Rational(str(v))
        return f"{v.p}/{v.q}" if v.is_Rational else None

    if sset == S.EmptySet:
        return "none"
    if sset == S.Reals:
        return "all"
    if isinstance(sset, FiniteSet) and len(sset) == 1:
        n = num(next(iter(sset)))
        return f"eq:{n}" if n else None
    if isinstance(sset, Interval):
        if sset.sup == oo and sset.inf != -oo:
            n = num(sset.inf)
            return f"{'gt' if sset.left_open else 'ge'}:{n}" if n else None
        if sset.inf == -oo and sset.sup != oo:
            n = num(sset.sup)
            return f"{'lt' if sset.right_open else 'le'}:{n}" if n else None
    return None


def _has_distributable(expr) -> bool:
    """Un produit contient-il une somme où figure x (une parenthèse à développer) ?"""
    if isinstance(expr, Mul) and any(isinstance(a, Add) and a.has(X) for a in expr.args):
        return True
    return any(_has_distributable(a) for a in expr.args)


def _substitute(expr_text: str, value) -> str:
    """Remplace x par une valeur dans le texte d'une expression (3*x + 5, x = 5 -> 3*5 + 5)."""
    import re

    v = str(value)
    if v.startswith("-") or "/" in v:
        v = f"({v})"
    out = re.sub(r"(?<=[\d)])\s*x", f"*{v}", expr_text)
    return re.sub(r"\bx\b", v, out)
