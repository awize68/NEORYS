"""Échelle d'indices progressifs du tuteur : choix DÉTERMINISTE de l'indice suivant.

Quand l'élève se trompe, ou quand il demande de l'aide, le tuteur propose des indices de plus en
plus précis, sans jamais donner la solution de l'exercice (hints.yaml du pack) :

  1. relance         : une question générale (texte du pack) ;
  2. où et pourquoi  : calculé par le moteur de domaine. Erreur : la ligne qui change les solutions et
                       un contre-exemple choisi parmi les solutions de la ligne FAUSSE (jamais une
                       solution de l'exercice). Blocage : la prochaine opération utile ;
  3. la règle        : la règle de cours concernée (texte du pack) et la fiche méthode à relire ;
  4. un exemple semblable entièrement résolu (pack), revérifié par le moteur et différent de l'exercice.

L'échelle suit l'erreur type reconnue par le moteur (M01…), sinon la compétence principale de
l'activité (C1…). Le LLM n'intervient pas ici : il peut seulement reformuler un texte de niveau 1 ou 3.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.domain_engines import Analysis, DomainEngine, Response
from app.domain_engines.base import is_construction
from app.i18n.messages import tr
from app.packs.schema import Activity, HintLadder, Pack

LEVELS = {1: "nudge", 2: "locate", 3: "rule", 4: "example"}
class _Labels(dict):
    """Libellés traduits à la lecture (langue de la requête)."""

    def __getitem__(self, key):
        return tr(f"hint.level.{key}")

    def get(self, key, default=None):
        return self[key] if key in self else default


LEVEL_LABEL = _Labels.fromkeys(range(6))
MAX_LEVEL = 4
SOLUTION_LEVEL = 5
"""Trace d'une solution affichée (porte de sortie) : l'essai ne compte pas comme une réussite."""

MOVES = ("expand", "gather_x", "remove_constant", "divide", "divide_negative")
"""Prochaines opérations que le moteur sait proposer (texte : hint.move.<code>)."""
REL_WORD = {"=": "=", "<": "<", ">": ">", "<=": "≤", ">=": "≥"}


@dataclass
class Situation:
    """Ce que le moteur voit dans la réponse en cours."""

    kind: str
    """error | stuck | number_line | context | done | unreadable"""
    misconception: str | None = None
    competency: str | None = None
    line: int | None = None
    """Ligne concernée (0 = 1re ligne de l'élève)."""
    message: str | None = None


@dataclass
class Hint:
    level: int
    kind: str
    situation: str
    text: str
    ladder: str | None = None
    focus: str | None = None
    misconception: str | None = None
    competency: str | None = None
    line: int | None = None
    details: dict[str, Any] = field(default_factory=dict)
    max_level: int = MAX_LEVEL
    exhausted: bool = False

    @property
    def counts(self) -> bool:
        """Un vrai indice (niveau 1 à 4) : il est enregistré comme trace et pèse sur la maîtrise."""
        return self.level > 0

    def as_dict(self) -> dict[str, Any]:
        return {"level": self.level, "level_label": LEVEL_LABEL[self.level], "kind": self.kind,
                "situation": self.situation, "text": self.text, "ladder": self.ladder, "focus": self.focus,
                "misconception": self.misconception, "competency": self.competency, "line": self.line,
                "details": self.details, "max_level": self.max_level, "exhausted": self.exhausted}


def usable(h: HintLadder) -> bool:
    return h.validation_status not in ("rejected", "to_review")


def _main_competencies(act: Activity) -> list[str]:
    return [c.id for c in act.competencies if c.role == "main"] + [c.id for c in act.competencies
                                                                    if c.role != "main"]


def situation_of(engine: DomainEngine, act: Activity, resp: Response, res: Analysis) -> Situation:
    comp = (_main_competencies(act) or [None])[0]
    if res.unreadable_line is not None or (res.message and res.message_code != "no_answer"):
        return Situation("unreadable", line=res.unreadable_line, competency=comp, message=res.message)
    if res.rupture_line is not None:
        return Situation("error", misconception=res.misconception, competency=comp, line=res.rupture_line)
    if resp.steps and not engine.is_solved_form(resp.steps[-1]):
        # Toutes les lignes gardent les solutions de l'énoncé, mais x n'est pas encore isolé.
        return Situation("stuck", competency=comp, line=len(resp.steps) - 1)
    if not resp.steps and resp.final_answer is None and res.message_code == "no_answer":
        return Situation("stuck", competency=comp)
    if res.misconception and res.detector == "notation":
        return Situation("number_line", misconception=res.misconception, competency=comp)
    if res.misconception and res.detector == "context":
        return Situation("context", misconception=res.misconception, competency=comp)
    if res.correct or (res.core_correct and not resp.number_line and resp.context_answer is None):
        return Situation("done", competency=comp)
    return Situation("error", misconception=res.misconception, competency=comp)


def ladder_for(pack: Pack, act: Activity, sit: Situation) -> HintLadder | None:
    ladders = [h for h in pack.hints.values() if usable(h)]
    if sit.misconception:
        h = next((h for h in ladders if h.misconception == sit.misconception), None)
        if h:
            return h
    for c in _main_competencies(act):
        h = next((h for h in ladders if h.competency == c), None)
        if h:
            return h
    return None


def example_out(engine: DomainEngine, pack: Pack, h: HintLadder, act: Activity) -> dict[str, Any] | None:
    """Exemple semblable revérifié par le moteur ; None s'il échoue ou s'il pose le même problème que l'activité."""
    if h.example is None:
        return None
    comps = [h.competency] if h.competency else list(pack.misconceptions[h.misconception].competencies) \
        if h.misconception in pack.misconceptions else []
    ex_act = h.example.as_activity(h.example_code(), comps)
    if engine.check_activity(ex_act) or engine.same_problem(ex_act, act):
        return None
    ex = h.example
    if ex.figure is not None:
        from app.figures.check import replay

        return {"title": ex.title, "statement": ex.statement, "lines": [], "solution": None, "number_line": None,
                "conclusion": ex.conclusion, "check": None, "figure": replay(ex.figure),
                "verified_by": "figures@1"}
    return {"title": ex.title, "statement": ex.statement,
            "lines": [{"text": line, "comment": ex.comments[i] if i < len(ex.comments) else None}
                      for i, line in enumerate(ex.worked_solution)],
            "solution": ex.expected.get("solution"), "number_line": ex.expected.get("number_line"),
            "conclusion": ex.conclusion, "check": engine.solution_check(ex_act),
            "verified_by": f"{engine.id}@{engine.version}"}


def _line_name(i: int) -> str:
    return tr("hint.firstLine") if i == 0 else tr("hint.lineN", n=i + 1)


def _locate(engine: DomainEngine, act: Activity, resp: Response, sit: Situation) -> tuple[str, dict[str, Any]]:
    """Niveau 2, calculé par le moteur (ou, pour une construction, par app/figures)."""
    if is_construction(act):
        return _locate_figure(act, resp, sit)
    if sit.kind == "number_line":
        nl = resp.number_line or {}
        return tr("hint.numberLine", bound=nl.get("bound", "?")), {}
    if sit.kind == "context":
        return tr("hint.context"), {}
    if sit.kind == "stuck":
        ref = resp.steps[-1] if resp.steps else act.math.get("relation", "")
        move = engine.next_move(ref)
        intro = tr("hint.linesOk") if resp.steps else tr("hint.startFrom")
        if move:
            return intro + tr("hint.nextStep", move=tr(f"hint.move.{move}")), {"move": move}
        return intro + tr("hint.almostAlone"), {}
    # erreur
    if sit.line is None:
        if not resp.steps:
            return tr("hint.writeLines"), {}
        return tr("hint.incomplete"), {}
    k = sit.line
    prev = act.math.get("relation", "") if k == 0 else resp.steps[k - 1]
    where = tr("hint.compareFirst") if k == 0 else tr("hint.lookBetween", a=k, b=k + 1)
    details: dict[str, Any] = {"from_line": k - 1, "to_line": k}
    check = engine.counter_check(prev, resp.steps[k])
    if check is None:
        return tr("hint.notSame", where=where), details
    v = check["value"]
    before, after = check["lines"]
    before_name = tr("hint.statement") if k == 0 else _line_name(k - 1)
    text = tr("hint.counter", where=where, v=v, after_name=_line_name(k),
              after=f"{after['left']} {REL_WORD[after['op']]} {after['right']}", before_name=before_name,
              before=f"{before['left']} {REL_WORD[before['op']]} {before['right']}")
    return text, details | {"counter_check": check}


def _locate_figure(act: Activity, resp: Response, sit: Situation) -> tuple[str, dict[str, Any]]:
    """Construction : combien d'objets attendus sont déjà justes, puis la prochaine étape qui manque."""
    from app.figures.check import analyze as figure_analyze
    from app.figures.check import next_step

    r = figure_analyze(act.figure, resp.figure)
    step = next_step(act.figure, resp.figure)
    text = (tr("figure.hint.empty") if r["empty"] else tr("figure.hint.noneYet") if r["count"] == 0
            else tr("figure.hint.found", count=r["count"], n=r["count"], total=r["total"]))
    if step:
        text += " " + tr("figure.hint.next", step=step["say"])
    return text, {"figure_step": step["id"] if step else None}


def available_levels(engine: DomainEngine, pack: Pack, h: HintLadder | None, act: Activity) -> int:
    if h is None:
        return 2
    return 4 if example_out(engine, pack, h, act) is not None else 3


def next_hint(pack: Pack, engine: DomainEngine, act: Activity, resp: Response,
              previous: dict[str, int] | None = None) -> Hint:
    """Indice suivant pour la réponse en cours. `previous` : niveau déjà atteint par échelle (focus)."""
    previous = previous or {}
    res = engine.analyze(act, resp, pack.misconceptions_for(act))
    sit = situation_of(engine, act, resp, res)
    if sit.kind == "unreadable":
        return Hint(0, "message", sit.kind, (sit.message or tr("hint.unreadable")) + tr("hint.checkWriting"),
                    line=sit.line)
    if sit.kind == "done":
        text = tr("hint.allRight")
        if "number_line" in act.expected and not resp.number_line:
            text += tr("hint.todoNumberLine")
        elif "context_answer" in act.expected and resp.context_answer is None:
            text += tr("hint.todoContext")
        else:
            text += tr("hint.canSave")
        return Hint(0, "message", sit.kind, text)

    h = ladder_for(pack, act, sit)
    focus = h.id if h else f"{sit.kind}:{sit.competency}"
    top = available_levels(engine, pack, h, act)
    level = min(previous.get(focus, 0) + 1, top)
    exhausted = previous.get(focus, 0) >= top
    hint = Hint(level, LEVELS[level], sit.kind, "", ladder=h.id if h else None, focus=focus,
                misconception=sit.misconception, competency=h.competency if h and h.competency else sit.competency,
                line=sit.line, max_level=top, exhausted=exhausted)
    if level == 1 and h:
        hint.text = (h.nudge_error or h.nudge) if sit.kind == "error" and not h.misconception else h.nudge
    elif level == 3 and h:
        hint.text = h.rule
        if h.method and h.method in pack.methods:
            hint.details["method"] = {"code": h.method, "label": pack.methods[h.method].label}
    elif level == 4 and h:
        ex = example_out(engine, pack, h, act)
        hint.details["example"] = ex
        hint.text = tr("figure.hint.example" if ex and ex.get("figure") else "hint.example")
    elif level == 1:  # pas d'échelle dans le pack pour cette activité
        hint.text = tr("hint.reread")
    else:  # niveau 2, calculé par le moteur
        hint.text, hint.details = _locate(engine, act, resp, sit)
    if exhausted:
        hint.text += tr("hint.exhausted")
    return hint


# --------------------------------------------------------------------------- reformulation par le LLM
REPHRASABLE_LEVELS = (1, 2, 3)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def rephrasing_is_safe(original: str, rephrased: str) -> bool:
    """Garde-fou : une reformulation n'apporte aucun nombre absent de l'indice d'origine (pas de calcul,
    pas de solution). Sinon on garde le texte du pack."""
    allowed = {n.replace(",", ".") for n in _NUMBER.findall(original)}
    return all(n.replace(",", ".") in allowed for n in _NUMBER.findall(rephrased))


def _progress_text(n_ok: int, total: int) -> str:
    if total == 0:
        return ""
    return tr("hint.progress", count=n_ok, n=n_ok, total=total)


def line_check(engine: DomainEngine, act: Activity, resp: Response, pack: Pack) -> dict[str, Any]:
    """Vérification ligne par ligne montrée à l'élève pendant qu'il écrit.

    Elle dit quelles lignes gardent les solutions et laquelle les change, sans jamais donner la solution
    attendue ni nommer l'erreur type (ce sont les niveaux 2 et 3 de l'échelle d'indices). Elle donne aussi
    une marque de progrès concrète (« 2 lignes justes sur 3 ») et un message encourageant.
    """
    res = engine.analyze(act, resp, pack.misconceptions_for(act))
    sit = situation_of(engine, act, resp, res)
    if res.figure is not None:
        f = res.figure
        progress = tr("figure.progress", count=f["count"], n=f["count"], total=f["total"]) if f["count"] else ""
        message = tr({"stuck": "figure.check.start", "error": "figure.check.notYet", "done": "figure.check.done"}
                     .get(sit.kind, "figure.check.notYet"))
        return {"lines": [], "situation": sit.kind, "solved": sit.kind == "done", "correct": res.correct,
                "message": message, "progress": {"ok": f["count"], "total": f["total"], "text": progress},
                "wrong_line": None, "hint_available": sit.kind != "done", "engine": "figures@1"}
    lines = []
    for i, text in enumerate(resp.steps):
        if res.unreadable_line is not None and i >= res.unreadable_line:
            status = "unreadable" if i == res.unreadable_line else "unchecked"
        elif res.rupture_line is not None and i >= res.rupture_line:
            status = "wrong" if i == res.rupture_line else "unchecked"
        else:
            status = "ok"
        lines.append({"text": text, "status": status})
    n_ok = sum(1 for x in lines if x["status"] == "ok")
    wrong = next((i for i, x in enumerate(lines) if x["status"] in ("wrong", "unreadable")), None)
    progress = _progress_text(n_ok, len(lines))
    if sit.kind == "error" and wrong is not None:
        message = (tr("check.firstWrong") if wrong == 0 else
                   (tr("check.firstNOk", n=n_ok) if n_ok > 1 else tr("check.firstOk"))
                   + tr("check.goodStart", n=wrong + 1))
    else:
        message = {
            "unreadable": lambda: tr("check.unreadable", n=(res.unreadable_line or 0) + 1),
            "error": lambda: tr("check.error"),
            "stuck": lambda: tr("check.stuck", progress=progress) if resp.steps else tr("check.start"),
            "number_line": lambda: tr("check.numberLine"),
            "context": lambda: tr("check.context"),
            "done": lambda: tr("check.done"),
        }[sit.kind]()
    return {"lines": lines, "situation": sit.kind, "solved": sit.kind == "done", "correct": res.correct,
            "message": message, "progress": {"ok": n_ok, "total": len(lines), "text": progress},
            "wrong_line": wrong, "hint_available": sit.kind not in ("done", "unreadable"),
            "engine": f"{engine.id}@{engine.version}"}


# --------------------------------------------------------------------------- porte de sortie : la solution
def solution_unlock(pack: Pack, hints_exhausted: bool, same_line_errors: int = 0,
                    minutes_without_progress: float = 0) -> str | None:
    """Raison pour laquelle l'élève peut afficher la solution, ou None (mastery_policy.yaml, hints.solution)."""
    rule = pack.policy.hints.solution
    if rule.after_all_hints and hints_exhausted:
        return tr("unlock.allHints")
    if rule.after_errors_on_same_line and same_line_errors >= rule.after_errors_on_same_line:
        return tr("unlock.sameLine", n=same_line_errors)
    if rule.after_minutes_without_progress and minutes_without_progress >= rule.after_minutes_without_progress:
        return tr("unlock.minutes", n=f"{rule.after_minutes_without_progress:g}")
    return None


def solution_out(engine: DomainEngine, act: Activity) -> dict[str, Any] | None:
    """La solution rédigée de l'exercice : le corrigé validé du pack, revérifié par le moteur (rien d'inventé).
    None si l'activité n'a pas de corrigé ligne à ligne ou s'il ne passe pas la vérification."""
    if is_construction(act):
        if engine.check_activity(act):
            return None
        from app.figures.check import replay

        return {"statement": act.statement, "lines": [], "solution": None, "number_line": None, "context_answer": None,
                "check": None, "figure": replay(act.figure), "verified_by": "figures@1"}
    if not act.worked_solution or engine.check_activity(act):
        return None
    ctx = act.expected.get("context_answer")
    return {"statement": act.statement,
            "lines": [{"text": line, "comment": None} for line in act.worked_solution],
            "solution": act.expected.get("solution"), "number_line": act.expected.get("number_line"),
            "context_answer": ctx, "check": engine.solution_check(act),
            "verified_by": f"{engine.id}@{engine.version}"}


TWIN_ROLES = {"practice": 0, "remediation": 1, "discriminating": 2, "verification": 3}


def twin_activity(pack: Pack, engine: DomainEngine, act: Activity, misconception: str | None = None,
                  done: set[str] | None = None) -> Activity | None:
    """Exercice jumeau à refaire seul après avoir vu la solution : même type, même compétence principale,
    qui discrimine la même erreur type si possible, jamais le même énoncé. On préfère l'entraînement ; une
    activité de vérification n'est proposée qu'en dernier recours, et jamais une question d'évaluation."""
    done = done or set()
    mains = {c.id for c in act.competencies if c.role == "main"}
    cands = []
    for a in pack.activities.values():
        if a.id == act.id or a.role not in TWIN_ROLES or a.type != act.type or not (a.worked_solution
                                                                                    or is_construction(a)):
            continue
        if engine.same_problem(a, act):
            continue
        shared = mains & {c.id for c in a.competencies if c.role == "main"}
        if not shared:
            continue
        gap = abs((a.difficulty or 1) - (act.difficulty or 1))
        cands.append(((misconception not in a.discriminates) if misconception else 0, a.id in done, gap,
                      TWIN_ROLES[a.role], -len(shared), a.id, a))
    return min(cands, key=lambda c: c[:6])[-1] if cands else None
