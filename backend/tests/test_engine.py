"""Moteur algébrique : diagnostic déterministe ligne à ligne (décision D7)."""
from __future__ import annotations

import pytest

from app.domain_engines import Response, get_engine

ENGINE = get_engine("algebra.linear_1var")


def analyze(pack, code, **resp):
    return ENGINE.analyze(pack.activity_or_item(code), Response(**resp), pack.misconceptions)


def test_eleve_a_transposition_without_sign_change(pack):
    """3x + 5 = 20 -> 3x = 20 + 5 -> x = 25/3 : rupture ligne 2 (index 1), M01 reconnue par mutation."""
    a = analyze(pack, "E01", steps=["3x + 5 = 20", "3x = 20 + 5", "3x = 25", "x = 25/3"])
    assert not a.correct
    assert a.rupture_line == 1
    assert a.misconception == "M01"
    assert a.detector == "step_mutation"
    assert a.line_results == [True, False, True, True]
    assert a.line_solutions[0] == "x = 5" and a.line_solutions[1] == "x = 25/3"


def test_correct_steps(pack):
    a = analyze(pack, "E01", steps=["3*x + 5 = 20", "3*x = 15", "x = 5"])
    assert a.correct and a.core_correct and a.rupture_line is None and a.misconception is None


def test_final_answer_only_is_correct_but_without_steps(pack):
    a = analyze(pack, "E01", final_answer="5")
    assert a.correct and not a.with_steps


def test_answer_signature_detects_misconception_without_steps(pack):
    """Réponse finale seule « 25/3 » : M01 reconnue par signature (confiance basse)."""
    a = analyze(pack, "E01", final_answer="25/3")
    assert a.misconception == "M01" and a.detector == "answer_signature"


def test_inequality_direction_not_changed(pack):
    a = analyze(pack, "E10", steps=["-2x < 6", "x < 6/(-2)", "x < -3"])
    assert a.misconception == "M02" and a.rupture_line == 1


def test_unicode_input_is_accepted(pack):
    a = analyze(pack, "E12", steps=["−x ≤ 5", "x ⩾ −5"])
    assert a.correct


@pytest.mark.parametrize("closed,side,ok,mis", [
    (False, "right", True, None),
    (True, "right", False, "M05"),   # borne incluse au lieu d'exclue
    (False, "left", False, None),    # mauvais côté : pas une erreur de borne
])
def test_number_line_representation(pack, closed, side, ok, mis):
    a = analyze(pack, "E13", steps=["3x > 9", "x > 3"], number_line={"bound": "3", "closed": closed, "side": side})
    assert a.correct is ok
    assert a.misconception == mis


def test_context_answer_required(pack):
    item = "A1-Q6"
    no_conclusion = analyze(pack, item, steps=["6x <= 45", "x <= 45/6"])
    assert no_conclusion.core_correct and not no_conclusion.correct and no_conclusion.misconception == "M07"
    with_conclusion = analyze(pack, item, steps=["6x <= 45", "x <= 15/2"], context_answer=7)
    assert with_conclusion.correct


def test_unreadable_line_does_not_crash(pack):
    a = analyze(pack, "E01", steps=["3x + 5 = 20", "3x = ??"])
    assert not a.correct and a.unreadable_line == 1 and a.message


def test_unrecognized_error_has_no_misconception(pack):
    a = analyze(pack, "E01", steps=["3x + 5 = 20", "3x = 14", "x = 14/3"])
    assert not a.correct and a.rupture_line == 1 and a.misconception is None
