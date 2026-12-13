#!/usr/bin/env python3
"""Validation du pack de chapitre et rejeu déterministe du scénario de démonstration.

Ce script n'est PAS le backend. C'est un outil de conception qui :
  1. vérifie la cohérence du pack (identifiants uniques, références valides) ;
  2. vérifie avec SymPy chaque énoncé, corrigé, représentation sur la droite graduée et réponse de contexte ;
  3. rejoue les traces des élèves fictifs avec les règles du moteur pédagogique
     (équivalence ligne à ligne, détecteurs d'erreurs types, preuves, maîtrise, diagnostics,
     décisions du tuteur) et vérifie qu'elles produisent les résultats annotés ;
  4. écrit data/demo/expected_states.yaml, l'état attendu après chaque séance,
     qui servira de jeu de test de référence au futur moteur du backend.

Usage : python tools/validate_pack.py [--pack data/packs/maths-equations-inequations-1] [--write]
Dépendances : sympy, pyyaml.
"""
from __future__ import annotations

import argparse
import copy
import math
import sys
from collections import defaultdict
from pathlib import Path

import yaml
from sympy import Eq, FiniteSet, Interval, Rational, S, Symbol, expand, oo, solveset, sympify
from sympy.core.relational import Ge, Gt, Le, Lt
from sympy.parsing.sympy_parser import parse_expr

X = Symbol("x", real=True)
LOCALS = {"x": X, "oo": oo}
OPS = ["<=", ">=", "<", ">", "="]
REL = {"<": Lt, ">": Gt, "<=": Le, ">=": Ge}
ROOT = Path(__file__).resolve().parent.parent

errors: list[str] = []


def fail(msg: str) -> None:
    errors.append(msg)


# --------------------------------------------------------------------------- maths
def parse(s: str, evaluate: bool = True):
    return parse_expr(str(s), local_dict=LOCALS, evaluate=evaluate)


def parse_rel(s: str, evaluate: bool = True):
    s = str(s)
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


def answer_set(ans) -> object:
    """Réponse de l'élève ou attendue -> ensemble de solutions."""
    rel = parse_rel(ans)
    if rel is None:
        return FiniteSet(parse(ans))
    return solset(rel)


def number_line_set(nl: dict):
    """Représentation sur la droite graduée -> ensemble.
    nl = {bound: borne, closed: borne incluse ?, side: right|left (côté colorié)}."""
    b = parse(nl["bound"])
    if nl["side"] == "right":
        return Interval(b, oo, left_open=not nl["closed"])
    return Interval(-oo, b, right_open=not nl["closed"])


def linear_form(rel):
    """a*x + k (op) 0  ->  (a, op, c) avec a*x (op) c."""
    lhs, op, rhs = rel
    d = expand(lhs - rhs)
    return d.coeff(X, 1), op, -d.subs(X, 0)


def partial_distribution(expr):
    """k*(u + v) -> k*u + v  (développement partiel), sur un arbre non évalué."""
    from sympy import Add, Mul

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


def mutations(name: str, prev_text: str):
    """Transformations FAUTIVES connues appliquées à une ligne (relation)."""
    rel = parse_rel(prev_text)
    lhs, op, rhs = rel
    a, _, c = linear_form(rel)
    out = []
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


def integer_answer(sset, rule: str):
    if rule == "max_integer":
        sup = sset.sup
        v = math.floor(sup)
        return v - 1 if (v == sup and sup not in sset) else v
    if rule == "min_integer":
        inf = sset.inf
        v = math.ceil(inf)
        return v + 1 if (v == inf and inf not in sset) else v
    raise ValueError(rule)


# --------------------------------------------------------------------------- chargement
def load(path: Path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_pack(pack_dir: Path):
    manifest = load(pack_dir / "pack.yaml")
    files = manifest["files"]
    pack = {"manifest": manifest}
    for key in ["concepts", "prerequisites", "competencies", "misconceptions", "interventions",
                "activities", "assessments", "mastery_policy"]:
        pack[key] = load(pack_dir / files[key])
    if not (pack_dir / files["course"]).exists():
        fail("course.md manquant")
    return pack


# --------------------------------------------------------------------------- 1. cohérence
def check_references(pack):
    concepts = {c["id"] for c in pack["concepts"]["concepts"]}
    prereqs = {p["id"] for p in pack["prerequisites"]["prerequisites"]}
    comps = {c["id"]: c for c in pack["competencies"]["competencies"]}
    miscs = {m["id"]: m for m in pack["misconceptions"]["misconceptions"]}
    intvs = {i["id"]: i for i in pack["interventions"]["interventions"]}
    acts = {a["id"]: a for a in pack["activities"]["activities"]}
    items = {it["id"]: it for a in pack["assessments"]["assessments"] for it in a["items"]}

    all_ids = list(concepts) + list(prereqs) + list(comps) + list(miscs) + list(intvs) + list(acts) + list(items)
    dup = {i for i in all_ids if all_ids.count(i) > 1}
    if dup:
        fail(f"identifiants dupliqués : {sorted(dup)}")

    for r in pack["concepts"]["relations"]:
        for k in ("from", "to"):
            if r[k] not in concepts:
                fail(f"relation de notion vers {r[k]} inconnu")
    for c in comps.values():
        for k in c["concepts"]:
            if k not in concepts:
                fail(f"{c['id']} : notion {k} inconnue")
        for p in c["prerequisites"]:
            if p not in prereqs:
                fail(f"{c['id']} : prérequis {p} inconnu")
        for r in c["requires"]:
            if r not in comps:
                fail(f"{c['id']} : compétence requise {r} inconnue")
    for m in miscs.values():
        for c in m["competencies"]:
            if c not in comps:
                fail(f"{m['id']} : compétence {c} inconnue")
        for i in m["interventions"]:
            if i not in intvs:
                fail(f"{m['id']} : intervention {i} inconnue")
    for i in intvs.values():
        for m in i["targets"]:
            if m not in miscs:
                fail(f"{i['id']} : erreur type {m} inconnue")
        for a in i["activities"] + i["verification"]:
            if a not in acts:
                fail(f"{i['id']} : activité {a} inconnue")
    for a in list(acts.values()) + list(items.values()):
        for c in a["competencies"]:
            if c["id"] not in comps:
                fail(f"{a['id']} : compétence {c['id']} inconnue")
        for m in a.get("discriminates", []):
            if m not in miscs:
                fail(f"{a['id']} : erreur type {m} inconnue")
    return comps, miscs, intvs, acts, items


# --------------------------------------------------------------------------- 2. maths du pack
def check_item_math(it):
    t, rel_s, exp = it["type"], it["math"]["relation"], it["expected"]
    rel = parse_rel(rel_s)
    target = solset(rel)
    if t in ("equation", "inequation", "problem", "number_line"):
        if answer_set(exp["solution"]) != target:
            fail(f"{it['id']} : solution attendue {exp['solution']} ≠ {target}")
        ws = it.get("worked_solution", [])
        if ws:
            if solset(parse_rel(ws[0])) != target:
                fail(f"{it['id']} : 1re ligne du corrigé différente de l'énoncé")
            for i in range(1, len(ws)):
                if solset(parse_rel(ws[i])) != solset(parse_rel(ws[i - 1])):
                    fail(f"{it['id']} : corrigé non équivalent ligne {i} ({ws[i]})")
        if "number_line" in exp and number_line_set(exp["number_line"]) != target:
            fail(f"{it['id']} : droite graduée {exp['number_line']} ≠ {target}")
        if "context_answer" in exp and integer_answer(target, exp["context_rule"]) != exp["context_answer"]:
            fail(f"{it['id']} : réponse de contexte {exp['context_answer']} incorrecte")
    elif t == "verification":
        cand = parse(it["math"]["candidate"])
        ok = cand in target
        if ok != exp["boolean"]:
            fail(f"{it['id']} : la vérification devrait donner {ok}")
    elif t == "true_false":
        ok = answer_set(it["math"]["claim"]) == target
        if ok != exp["boolean"]:
            fail(f"{it['id']} : l'affirmation est {ok}")
    elif t == "identification":
        f = exp["fields"]
        lhs, op, rhs = rel
        if "left_member" in f and expand(parse(f["left_member"]) - lhs) != 0:
            fail(f"{it['id']} : premier membre incorrect")
        if "right_member" in f and expand(parse(f["right_member"]) - rhs) != 0:
            fail(f"{it['id']} : second membre incorrect")
        if "left_coefficient" in f and expand(lhs).coeff(X, 1) != parse(f["left_coefficient"]):
            fail(f"{it['id']} : coefficient incorrect")


# --------------------------------------------------------------------------- 3. moteur (prototype)
def detect_step(miscs, prev_text, cur_set):
    for m in miscs.values():
        for d in m["detectors"]:
            if d["type"] == "step_mutation":
                for cand in mutations(d["mutation"], prev_text):
                    if solset(cand) == cur_set:
                        return m["id"], "step_mutation"
    return None, None


def detect_signature(miscs, statement, ans_set):
    for m in miscs.values():
        for d in m["detectors"]:
            if d["type"] == "answer_signature":
                for cand in mutations(d["mutation"], statement):
                    if solset(cand) == ans_set:
                        return m["id"], "answer_signature"
    return None, None


def evaluate(ev, it, miscs):
    """Analyse déterministe d'une trace. Renvoie un dict de résultat."""
    t = it["type"]
    res = {"correct": False, "misconception": None, "detector": None, "rupture_line": None,
           "with_steps": bool(ev.get("steps")), "core_correct": False}
    if t in ("equation", "inequation", "problem", "number_line"):
        target = solset(parse_rel(it["math"]["relation"]))
        if ev.get("steps"):
            lines = ev["steps"]
            sets = [solset(parse_rel(l)) for l in lines]
            if sets[0] != target:
                res["rupture_line"] = 0
            for i in range(1, len(lines)):
                if sets[i] != sets[i - 1]:
                    res["rupture_line"] = i
                    res["misconception"], res["detector"] = detect_step(miscs, lines[i - 1], sets[i])
                    break
            final = sets[-1]
        else:
            final = answer_set(ev["final_answer"])
            if final != target:
                res["misconception"], res["detector"] = detect_signature(miscs, it["math"]["relation"], final)
        res["core_correct"] = final == target
        ok = res["core_correct"]
        # contrôle de représentation : la droite graduée saisie est comparée à la réponse de l'élève lui-même
        if ev.get("number_line"):
            drawn = number_line_set(ev["number_line"])
            if drawn != final:
                ok = False
                flipped = (drawn.inf == final.inf and drawn.sup == final.sup)  # même borne, même côté
                if flipped and res["misconception"] is None:
                    res["misconception"], res["detector"] = "M05", "notation"
        # contrôle de contexte
        exp = it["expected"]
        if "context_answer" in exp and res["core_correct"]:
            if ev.get("context_answer") != exp["context_answer"]:
                ok = False
                if res["misconception"] is None:
                    res["misconception"], res["detector"] = "M07", "context"
        res["correct"] = ok
    elif t in ("verification", "true_false"):
        res["correct"] = res["core_correct"] = ev.get("boolean") == it["expected"]["boolean"]
    elif t == "identification":
        exp = it["expected"]["fields"]
        got = ev.get("fields", {})
        res["correct"] = res["core_correct"] = all(
            str(got.get(k, "")).replace(" ", "") == str(v).replace(" ", "") for k, v in exp.items())
    return res


def evidences_for(ev, it, res, miscs, policy):
    w = policy["evidence_weights"]
    sec = policy["secondary_role_factor"]
    role = it.get("role", "assessment")
    out = []
    mis = res["misconception"]
    mis_comps = set(miscs[mis]["competencies"]) if mis else set()
    if mis:
        for c in miscs[mis]["competencies"]:
            out.append({"competency": c, "polarity": -1, "weight": w["misconception_detected"],
                        "kind": "misconception_detected", "misconception": mis})
    if res["core_correct"]:
        if role in ("discriminating", "verification") or (role == "assessment" and it.get("discriminates")):
            kind = "verification_correct" if role == "verification" else "discriminating_correct"
        elif it["type"] in ("identification",):
            kind = "steps_correct"
        elif res["with_steps"]:
            kind = "steps_correct"
        else:
            kind = "final_answer_only_correct"
        for c in it["competencies"]:
            if c["id"] in mis_comps:
                continue
            f = 1 if c["role"] == "main" else sec
            out.append({"competency": c["id"], "polarity": 1, "weight": w[kind] * f, "kind": kind})
    elif not mis:
        kind = "unclassified_error" if res["with_steps"] else "final_answer_only_wrong"
        for c in it["competencies"]:
            if c["role"] == "main":
                out.append({"competency": c["id"], "polarity": -1, "weight": w[kind], "kind": kind})
    for e in out:
        e["event"] = ev["id"]
        e["session"] = ev["session"]
    return out


STRONG = {"discriminating_correct", "verification_correct"}


def mastery_state(evs, policy, active_diag: bool, resolving_diag: bool):
    """Les quatre états, évalués dans l'ordre de mastery_policy.yaml."""
    if not evs:
        return "not_observed"
    win = evs[-policy["window"]:]
    if evs[-1]["polarity"] < 0 or active_diag:
        return "fragile"
    pos = sum(e["weight"] for e in win if e["polarity"] > 0)
    strong = any(e["polarity"] > 0 and e["kind"] in STRONG for e in win)
    if pos >= 6 and strong and not any(e["polarity"] < 0 for e in evs[-3:]) and not resolving_diag:
        return "mastered"
    return "in_progress"


def replay(pack, demo, comps, miscs, intvs, acts, items):
    policy = pack["mastery_policy"]
    events = sorted(demo["events"], key=lambda e: (e["student"], e["at"]))
    by_student = defaultdict(list)
    for e in events:
        by_student[e["student"]].append(e)
    sessions = [s["id"] for s in demo["sessions"]]
    snapshots = {}
    log = []

    for student, evs in by_student.items():
        evidence = defaultdict(list)
        diags: dict[str, dict] = {}
        tried: dict[str, list] = defaultdict(list)
        done_acts = set()
        verif_progress: dict[str, set] = defaultdict(set)
        for sid in sessions:
            for ev in [e for e in evs if e["session"] == sid]:
                it = acts.get(ev.get("activity")) or items.get(ev.get("assessment_item"))
                res = evaluate(ev, it, miscs)
                done_acts.add(it["id"])
                exp = ev["expect"]
                if res["correct"] != exp["correct"]:
                    fail(f"{ev['id']} : correct={res['correct']} attendu {exp['correct']}")
                if res["misconception"] != exp.get("misconception"):
                    fail(f"{ev['id']} : erreur type {res['misconception']} attendue {exp.get('misconception')}")
                if "rupture_line" in exp and res["rupture_line"] != exp["rupture_line"]:
                    fail(f"{ev['id']} : rupture ligne {res['rupture_line']} attendue {exp['rupture_line']}")
                # (le contrôle diagnostics_after est fait plus bas, après la mise à jour des diagnostics)
                for e in evidences_for(ev, it, res, miscs, policy):
                    evidence[e["competency"]].append(e)
                log.append((ev["id"], it["id"], res["correct"], res["misconception"], res["detector"]))

                # --- cycle de vie des diagnostics
                mis = res["misconception"]
                if mis:
                    d = diags.get(mis)
                    if d is None or d["status"] == "rejected":
                        conf = "low" if res["detector"] == "answer_signature" else "medium"
                        diags[mis] = {"misconception": mis, "status": "confirmed" if conf == "high" else "open",
                                      "confidence": conf, "occurrences": [ev["id"]], "opened_in": sid,
                                      "interventions": []}
                    else:
                        d["occurrences"].append(ev["id"])
                        d["confidence"], d["status"] = "high", "confirmed"
                via = ev.get("via_intervention")
                if via and via not in tried_flat(tried):
                    for m in intvs[via]["targets"]:
                        if m in diags:
                            tried[m].append(via)
                            diags[m]["interventions"].append(via)
                if res["core_correct"] and not mis:
                    for m in it.get("discriminates", []) + ([] if not via else intvs[via]["targets"]):
                        d = diags.get(m)
                        if not d:
                            continue
                        if via and it["id"] in intvs[via]["verification"]:
                            verif_progress[(m, via)].add(it["id"])
                            if verif_progress[(m, via)] >= set(intvs[via]["verification"]):
                                d["status"], d["resolving_since"] = "resolving", sid
                        elif d["status"] == "open" and not d["interventions"] and it.get("role") in (
                                "discriminating", "verification"):
                            d["status"] = "rejected"
                        elif d["status"] == "resolving" and sid != d.get("resolving_since") and m in it.get(
                                "discriminates", []):
                            d["status"] = "resolved"
                if "next_after" in exp:
                    recos = recommend(diags, tried, done_acts, comps, miscs, intvs, acts)
                    got = [r.get("activity") or r.get("intervention") for r in recos]
                    if got != exp["next_after"]:
                        fail(f"{ev['id']} : le tuteur propose ensuite {got}, attendu {exp['next_after']}")
                for m, status in exp.get("diagnostics_after", {}).items():
                    got = diags.get(m, {}).get("status")
                    if got != status:
                        fail(f"{ev['id']} : diagnostic {m} = {got}, attendu {status}")

            # --- état après la séance + décision du tuteur
            def linked(c, statuses):
                return any(d["status"] in statuses and c in miscs[d["misconception"]]["competencies"]
                           for d in diags.values())

            state = {c: mastery_state(evidence[c], policy, linked(c, ("open", "confirmed")),
                                      linked(c, ("resolving",))) for c in comps}
            recos = recommend(diags, tried, done_acts, comps, miscs, intvs, acts)
            snapshots.setdefault(student, {})[sid] = {
                "mastery": state,
                "evidence_count": {c: len(evidence[c]) for c in comps if evidence[c]},
                "diagnostics": copy.deepcopy(list(diags.values())),
                "next_actions": recos,
            }
    return snapshots, log


def tried_flat(tried):
    return {i for v in tried.values() for i in v}


def topo_rank(comps):
    rank = {}

    def depth(c):
        if c not in rank:
            rank[c] = 0 if not comps[c]["requires"] else 1 + max(depth(r) for r in comps[c]["requires"])
        return rank[c]

    for c in comps:
        depth(c)
    return rank


def recommend(diags, tried, done_acts, comps, miscs, intvs, acts):
    rank = topo_rank(comps)
    conf_order = {"high": 0, "medium": 1, "low": 2}
    active = [d for d in diags.values() if d["status"] in ("open", "confirmed")]
    active.sort(key=lambda d: (min(rank[c] for c in miscs[d["misconception"]]["competencies"]),
                               conf_order[d["confidence"]]))
    out = []
    # les activités de vérification d'une intervention ne sont utilisées en pré-test qu'en dernier recours
    role_order = {"discriminating": 0, "practice": 1, "verification": 2, "remediation": 3}
    for d in active:
        m = d["misconception"]
        if d["confidence"] == "high":
            options = sorted([intvs[i] for i in miscs[m]["interventions"] if i not in tried[m]],
                             key=lambda i: i["priority"])
            if len(tried[m]) >= 2 or not options:
                out.append({"misconception": m, "action": "escalate_to_teacher"})
            else:
                out.append({"misconception": m, "action": "intervention", "intervention": options[0]["id"]})
        else:
            cands = sorted([a for a in acts.values() if m in a.get("discriminates", []) and a["id"] not in done_acts],
                           key=lambda a: (role_order[a["role"]], a["id"]))
            if cands:
                out.append({"misconception": m, "action": "discriminating_activity", "activity": cands[0]["id"]})
            else:
                out.append({"misconception": m, "action": "ask_teacher"})
    return out


# --------------------------------------------------------------------------- main
EXPECTED_DECISIONS = {
    # décisions du tuteur attendues après la séance 1 (cf. docs/04-scenario-demonstration.md)
    ("U-S-A", "S1"): [("M01", "intervention", "I01")],
    ("U-S-B", "S1"): [("M02", "discriminating_activity", "E12")],
    ("U-S-C", "S1"): [("M05", "discriminating_activity", "V04")],
    ("U-S-A", "S3"): [("M07", "discriminating_activity", "E14")],
    ("U-S-B", "S3"): [],
    ("U-S-C", "S3"): [],
    ("U-S-A", "S4"): [],  # E14 réussi n'écarte pas M07 ; c'est E16 (vérification) qui l'écarte
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", default=str(ROOT / "data/packs/maths-equations-inequations-1"))
    ap.add_argument("--demo", default=str(ROOT / "data/demo/learning_events.yaml"))
    ap.add_argument("--write", action="store_true", help="écrit data/demo/expected_states.yaml")
    args = ap.parse_args()

    pack = load_pack(Path(args.pack))
    comps, miscs, intvs, acts, items = check_references(pack)
    for it in list(acts.values()) + list(items.values()):
        check_item_math(it)
    # chaque exemple d'erreur type doit être reconnu par son propre détecteur
    for m in miscs.values():
        ex = m["example"]
        for d in m["detectors"]:
            if d["type"] in ("step_mutation", "answer_signature"):
                target = answer_set(ex["to"])
                if not any(solset(c) == target for c in mutations(d["mutation"], ex["from"])):
                    fail(f"{m['id']} : l'exemple n'est pas reconnu par {d['mutation']}")

    demo = load(Path(args.demo))
    snapshots, log = replay(pack, demo, comps, miscs, intvs, acts, items)

    for (student, sid), expected in EXPECTED_DECISIONS.items():
        got = [(r["misconception"], r["action"], r.get("intervention") or r.get("activity"))
               for r in snapshots[student][sid]["next_actions"]]
        if got != expected:
            fail(f"décision du tuteur {student}/{sid} : {got} attendu {expected}")

    print(f"Pack {pack['manifest']['id']} v{pack['manifest']['version']} : "
          f"{len(comps)} compétences, {len(miscs)} erreurs types, {len(intvs)} interventions, "
          f"{len(acts)} activités, {len(items)} questions d'évaluation.")
    print(f"Traces rejouées : {len(log)}")
    for ev_id, it_id, ok, mis, det in log:
        flag = "OK " if ok else "ERR"
        extra = f" -> {mis} ({det})" if mis else ""
        print(f"  {ev_id:9} {it_id:6} {flag}{extra}")
    print()
    for student, snaps in snapshots.items():
        print(student)
        for sid, s in snaps.items():
            ms = " ".join(f"{c}:{v}" for c, v in s["mastery"].items())
            ds = ", ".join(f"{d['misconception']}={d['status']}/{d['confidence']}" for d in s["diagnostics"]) or "-"
            na = ", ".join(f"{r['misconception']}->{r.get('intervention') or r.get('activity') or r['action']}"
                           for r in s["next_actions"]) or "-"
            print(f"  après {sid}: {ms}\n           diagnostics: {ds}\n           tuteur: {na}")

    expected_path = ROOT / "data/demo/expected_states.yaml"
    if not args.write and expected_path.exists():
        # test de non-régression : le rejeu doit redonner exactement l'état de référence
        if load(expected_path) != snapshots:
            fail("le rejeu diffère de data/demo/expected_states.yaml (relancer avec --write si le changement est voulu)")

    if args.write:
        out = ROOT / "data/demo/expected_states.yaml"
        header = "# FICHIER GÉNÉRÉ par tools/validate_pack.py --write. Ne pas modifier à la main.\n" \
                 "# État attendu de chaque élève après chaque séance (maîtrise, diagnostics, décisions du tuteur).\n"
        with open(out, "w", encoding="utf-8") as f:
            f.write(header)
            yaml.safe_dump(snapshots, f, allow_unicode=True, sort_keys=False)
        print(f"\nÉcrit : {out.relative_to(ROOT)}")

    if errors:
        print(f"\n{len(errors)} ERREUR(S) :")
        for e in errors:
            print("  -", e)
        sys.exit(1)
    print("\nValidation OK.")


if __name__ == "__main__":
    main()
