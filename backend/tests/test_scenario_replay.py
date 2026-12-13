"""Non-régression : le cœur du backend reproduit exactement le scénario de référence.

Les annotations `expect` de learning_events.yaml et le fichier expected_states.yaml
(générés par tools/validate_pack.py) sont la vérité terrain.
"""
from __future__ import annotations

import pytest

from app.core.timeline import StudentTimeline, replay_student
from app.core.tutor import recommend


def _students(demo):
    return demo.student_ids


@pytest.mark.parametrize("student", ["U-S-A", "U-S-B", "U-S-C"])
def test_each_trace_matches_annotation(pack, demo, student):
    tl = replay_student(pack, demo.traces(student), demo.session_ids)
    expect = {e["id"]: e["expect"] for e in demo.raw_events(student)}
    for p in tl.processed:
        exp = expect[p.trace.id]
        a = p.analysis
        assert a.correct == exp["correct"], p.trace.id
        assert a.misconception == exp.get("misconception"), p.trace.id
        if "rupture_line" in exp:
            assert a.rupture_line == exp["rupture_line"], p.trace.id


@pytest.mark.parametrize("student", ["U-S-A", "U-S-B", "U-S-C"])
def test_session_states_match_expected(pack, demo, expected_states, student):
    tl = replay_student(pack, demo.traces(student), demo.session_ids)
    for snap in tl.snapshots:
        assert snap.as_expected() == expected_states[student][snap.session], f"{student} après {snap.session}"


def test_tutor_decisions_after_session_1(pack, demo):
    """Le cœur de la démonstration : trois élèves, trois décisions différentes."""
    got = {}
    for s in ("U-S-A", "U-S-B", "U-S-C"):
        tl = replay_student(pack, demo.traces(s), demo.session_ids)
        got[s] = [d.as_expected() for d in tl.snapshots[0].decisions]
    assert got["U-S-A"] == [{"misconception": "M01", "action": "intervention", "intervention": "I01"}]
    assert got["U-S-B"] == [{"misconception": "M02", "action": "discriminating_activity", "activity": "E12"}]
    assert got["U-S-C"] == [{"misconception": "M05", "action": "discriminating_activity", "activity": "V04"}]


def test_no_mastery_on_remediation_day(pack, demo):
    """Décision D8 : aucune compétence visée par une remédiation n'est maîtrisée le jour même."""
    tl = replay_student(pack, demo.traces("U-S-A"), demo.session_ids)
    s2 = tl.snapshots[1]
    for c in pack.misconceptions["M01"].competencies:
        assert s2.mastery[c].state != "mastered"


def test_hypothesis_lifecycle(pack, demo):
    """Inès : confirmée -> en résolution -> résolue ; Sami : ouverte -> écartée."""
    ines = replay_student(pack, demo.traces("U-S-A"), demo.session_ids)
    m01 = ines.diags["M01"]
    assert [t.to_status for t in m01.transitions] == ["open", "confirmed", "resolving", "resolved"]
    sami = replay_student(pack, demo.traces("U-S-C"), demo.session_ids)
    assert [t.to_status for t in sami.diags["M05"].transitions] == ["open", "rejected"]


@pytest.mark.parametrize("student", ["U-S-A", "U-S-B", "U-S-C"])
def test_state_right_after_annotated_traces(pack, demo, student):
    """Annotations `diagnostics_after` / `next_after` : état juste après une trace, en cours de séance."""
    expect = {e["id"]: e["expect"] for e in demo.raw_events(student)}
    tl = StudentTimeline(pack)
    for sid in demo.session_ids:
        for tr in sorted((t for t in demo.traces(student) if t.session == sid), key=lambda t: str(t.occurred_at)):
            tl.process(tr)
            exp = expect[tr.id]
            for mis, status in exp.get("diagnostics_after", {}).items():
                assert tl.diags[mis].status == status, tr.id
            if "next_after" in exp:
                got = [d.activity or d.intervention for d in recommend(pack, tl.diags, tl.tried, tl.done_activities)]
                assert got == exp["next_after"], tr.id
        tl.close_session(sid)


def test_practice_success_does_not_reject_hypothesis(pack, demo):
    """Règle maintenue : E14 (entraînement) réussi laisse M07 ouverte ; E16 (vérification) l'écarte."""
    tl = replay_student(pack, demo.traces("U-S-A"), demo.session_ids)
    m07 = tl.diags["M07"]
    assert [t.to_status for t in m07.transitions] == ["open", "rejected"]
    assert m07.contradicting == ["LE-A-18"]
