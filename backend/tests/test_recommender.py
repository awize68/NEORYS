"""Recommandation de l'exercice suivant : remédiation d'abord, puis progression dans le graphe des compétences."""
from __future__ import annotations

from app.core.recommender import OpenRemediation, next_step


def test_a_new_student_starts_upstream_with_an_easy_activity(pack):
    s = next_step(pack, {}, set())
    assert s.kind == "progress" and s.competency == "C1"
    # C1 n'a qu'un exercice faisable dans « M'exercer » (E14) : E08, d'identification, se fait en classe.
    assert pack.activities[s.activity].type in ("equation", "inequation", "problem", "number_line")
    assert "C1" in s.rationale and "C1" not in s.student_message


def test_a_competency_waits_for_its_requirements(pack):
    # C2 requiert C1 : tant que C1 n'est pas au moins « en cours », on ne propose pas C2
    s = next_step(pack, {"C1": "fragile"}, set())
    assert s.competency == "C1"
    s = next_step(pack, {"C1": "mastered"}, set())
    assert s.competency == "C2"


def test_in_progress_prefers_a_discriminating_activity(pack):
    s = next_step(pack, {"C1": "mastered", "C2": "mastered", "C3": "in_progress"}, set())
    assert s.competency == "C3" and pack.activities[s.activity].role == "discriminating"
    assert "preuve forte" in s.rationale


def test_done_activities_and_reserved_roles_are_skipped(pack):
    done = {a.id for a in pack.activities.values() if "C1" in [k.id for k in a.competencies if k.role == "main"]}
    s = next_step(pack, {"C1": "fragile"}, done)
    assert s.activity not in done
    for st in [next_step(pack, {}, set()), next_step(pack, {"C1": "mastered"}, set())]:
        assert pack.activities[st.activity].role in ("practice", "discriminating")


def test_an_open_remediation_comes_first(pack):
    disc = next(a.id for a in pack.activities.values() if "M01" in a.discriminates and a.role == "discriminating")
    s = next_step(pack, {}, set(), [OpenRemediation("discriminating_activity", "M01", activity=disc)])
    assert s.kind == "remediation" and s.activity == disc and s.misconception == "M01"
    assert "M01" not in s.student_message and "erreur" not in s.student_message.lower()

    itv = pack.interventions[pack.misconceptions["M01"].interventions[0]]
    first = [*itv.activities, *itv.verification][0]
    s = next_step(pack, {}, {first}, [OpenRemediation("intervention", "M01", intervention=itv.id)])
    assert s.kind == "remediation" and s.activity != first and s.rule == "tutor_policy#3"


def test_escalated_difficulty_lets_progression_continue_or_hands_over(pack):
    esc = [OpenRemediation("escalate_to_teacher", "M01")]
    assert next_step(pack, {}, set(), esc).kind == "progress"
    everything = set(pack.activities)
    assert next_step(pack, {}, everything, esc).kind == "teacher"


def test_all_mastered_is_the_end_of_the_chapter(pack):
    s = next_step(pack, dict.fromkeys(pack.competencies, "mastered"), set())
    assert s.kind == "done" and s.activity is None


def test_only_exercises_the_student_can_open_are_recommended(pack):
    from app.core.recommender import next_step, playable

    # C6 en cours, E13 et E14 faits : il ne reste que E09 (vérification « Justifier »), introuvable dans M'exercer.
    mastery = {c: "mastered" for c in pack.competencies} | {"C6": "in_progress", "C7": "not_observed"}
    step = next_step(pack, mastery, {"E13", "E14"})
    assert step.activity != "E09"
    assert step.activity is None or playable(pack.activities[step.activity])


def test_next_activity_api(seeded_db):
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)

    def login(u):
        tok = client.post("/api/auth/login", json={"username": u, "password": "demo"}).json()["access_token"]
        return {"Authorization": f"Bearer {tok}"}

    me = client.get("/api/students/me/next", headers=login("tom"))
    assert me.status_code == 200, me.text
    out = me.json()
    assert out["activity"] and out["why"]
    assert "rationale" not in out and "misconception" not in out  # l'élève ne voit pas la justification interne
    sid = client.get("/api/auth/me", headers=login("tom")).json()["id"]
    prof = client.get(f"/api/students/{sid}/next", headers=login("martin")).json()
    assert prof["activity"] == out["activity"]
    assert prof["rule"].startswith(("progress", "tutor_policy", "confidence", "prereq"))


def test_nothing_new_to_work_on_still_offers_a_playable_exercise(pack):
    from app.core.recommender import playable

    # cas d'Inès : C6 en cours mais ses exercices faisables sont faits ; on ne la laisse pas sans exercice
    mastery = {c: "mastered" for c in pack.competencies} | {"C6": "in_progress", "C7": "not_observed"}
    step = next_step(pack, mastery, {"E13", "E14", "E16", "E09"}, confidence_share=0)
    assert step.activity and playable(pack.activities[step.activity])
    assert step.rule in ("progress#1", "progress#more") and "C" not in step.student_message.split("«")[0]


# --- Remontée aux prérequis des classes précédentes ---------------------------------------------------------
def test_prerequisite_state_needs_two_successes_after_a_gap():
    from app.core.recommender import prerequisite_state

    assert prerequisite_state([]) == "unchecked"
    assert prerequisite_state([True]) == "ok"
    assert prerequisite_state([False]) == "gap"
    assert prerequisite_state([False, True]) == "repairing"
    assert prerequisite_state([False, True, True]) == "ok"
    assert prerequisite_state([True, False]) == "gap"


def test_a_blocked_competency_goes_back_to_an_earlier_grade(pack):
    mastery = {"C1": "mastered", "C2": "mastered", "C3": "fragile"}
    # une seule erreur : pas encore bloquée, on reste dans le chapitre
    s = next_step(pack, mastery, set(), setbacks={"C3": 1}, confidence_share=0)
    assert s.kind == "progress" and s.competency == "C3"
    # deux erreurs récentes : on vérifie d'abord un prérequis de 4e ou de 5e de C3 (P2, P3)
    s = next_step(pack, mastery, set(), setbacks={"C3": 2}, confidence_share=0)
    assert s.kind == "prerequisite" and s.rule == "prereq#1" and s.prerequisite in ("P2", "P3")
    act = pack.activities[s.activity]
    assert act.prerequisite == s.prerequisite and act.role == "practice" and not act.competencies
    assert "rappel de" in s.student_message.lower() and "P2" not in s.student_message


def test_the_misconception_points_to_the_prerequisite_to_check_first(pack):
    # M06 (distributivité partielle) est liée au calcul littéral de 4e (P2) : on remonte d'abord vers P2,
    # avant l'intervention, qui n'a pas commencé.
    mastery = {"C1": "mastered", "C2": "mastered", "C3": "fragile"}
    itv = pack.misconceptions["M06"].interventions[0]
    recos = [OpenRemediation("intervention", "M06", intervention=itv)]
    s = next_step(pack, mastery, set(), recos, setbacks={"C3": 2}, confidence_share=0)
    assert s.prerequisite == "P2" and pack.prerequisites["P2"].level == "4e" and "M06" in s.rationale
    # lacune confirmée : exercices de remédiation sur P2
    s2 = next_step(pack, mastery, {s.activity}, recos, setbacks={"C3": 2},
                   prereq_results={"P2": [False]}, confidence_share=0)
    assert s2.rule == "prereq#2" and s2.prerequisite == "P2" and pack.activities[s2.activity].role == "remediation"
    # P2 acquis : on passe au prérequis suivant de C3 (P3, 5e), puis on revient au chapitre
    s3 = next_step(pack, mastery, {s.activity}, recos, setbacks={"C3": 2},
                   prereq_results={"P2": [False, True, True]}, confidence_share=0)
    assert s3.prerequisite == "P3"
    s4 = next_step(pack, mastery, {s.activity}, recos, setbacks={"C3": 2},
                   prereq_results={"P2": [True], "P3": [True]}, confidence_share=0)
    assert s4.kind == "remediation" and s4.rule == "tutor_policy#3"


def test_a_started_intervention_is_not_interrupted(pack):
    mastery = {"C1": "mastered", "C2": "mastered", "C3": "fragile"}
    itv = pack.interventions[pack.misconceptions["M06"].interventions[0]]
    first = [*itv.activities, *itv.verification][0]
    recos = [OpenRemediation("intervention", "M06", intervention=itv.id, started=True)]
    for share in (0, 1):
        s = next_step(pack, mastery, {first}, recos, setbacks={"C3": 3}, confidence_share=share)
        assert s.kind == "remediation" and s.rule == "tutor_policy#3"


def test_a_prerequisite_exercise_changes_neither_mastery_nor_diagnostics(pack):
    from app.core.timeline import StudentTimeline, TraceInput
    from app.domain_engines import Response

    pr = next(a for a in pack.activities.values() if a.prerequisite == "P2")
    tl = StudentTimeline(pack)
    # une distributivité partielle dans un rappel de 4e n'ouvre pas de diagnostic M06 dans le chapitre
    p = tl.process(TraceInput("t1", "S1", pr.id, Response(final_answer="3")))
    assert not p.analysis.core_correct and p.analysis.misconception is None
    assert p.evidence == [] and tl.diags == {}
    assert all(m.state == "not_observed" for m in tl.mastery().values())


# --- Exercices « confiance » (ratio 70/30) ------------------------------------------------------------------
def test_about_three_recommendations_out_of_ten_build_confidence(pack):
    from app.core.recommender import _confidence_turn, playable

    playables = [a for a in pack.activities if playable(pack.activities[a])]
    turns = [_confidence_turn(pack, set(playables[:n]), 0.3) for n in range(10)]
    assert sum(turns) == 3 and turns[3] and turns[6] and turns[9] and not any(turns[:3])
    assert not any(_confidence_turn(pack, set(playables[:n]), 0) for n in range(10))


def test_a_confidence_exercise_is_on_a_mastered_competency(pack):
    mastery = {"C1": "mastered", "C2": "mastered", "C3": "fragile"}
    s = next_step(pack, mastery, set(), confidence_share=1)
    assert s.kind == "confidence" and s.rule == "confidence#1" and mastery[s.competency] == "mastered"
    act = pack.activities[s.activity]
    assert all(mastery.get(k.id) == "mastered" for k in act.competencies if k.role == "main")
    assert "C2" not in s.student_message and "sais déjà" in s.student_message
    # rien de maîtrisé : pas d'exercice « confiance », la progression continue
    assert next_step(pack, {}, set(), confidence_share=1).kind == "progress"


def test_next_activity_api_goes_back_to_a_prerequisite(seeded_db, pack):
    """Tom fait deux fois la distributivité partielle (M06) : le moteur remonte au calcul littéral de 4e. Le
    rappel raté ne change ni sa maîtrise ni ses diagnostics, et la suite reprend la lacune."""
    from fastapi.testclient import TestClient

    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo
    from tests.conftest import DATA_DIR

    client = TestClient(app)

    def login(u):
        tok = client.post("/api/auth/login", json={"username": u, "password": "demo"}).json()["access_token"]
        return {"Authorization": f"Bearer {tok}"}

    tom, prof = login("tom"), login("martin")
    sid = client.get("/api/auth/me", headers=tom).json()["id"]
    try:
        for _ in range(2):
            r = client.post("/api/students/me/attempts", headers=tom, json={
                "activity": "E05", "steps": ["2*(x + 3) = 14", "2*x + 3 = 14", "2*x = 11", "x = 11/2"]})
            assert r.status_code == 201, r.text

        def nxt():
            out = client.get(f"/api/students/{sid}/next", headers=prof).json()
            if out["kind"] == "confidence":  # tour « confiance » : on le fait, puis on regarde la suite
                act = pack.activities[out["activity"]]
                client.post("/api/students/me/attempts", headers=tom,
                            json={"activity": act.id, "steps": act.worked_solution})
                out = client.get(f"/api/students/{sid}/next", headers=prof).json()
            return out

        out = nxt()
        assert out["kind"] == "prerequisite" and out["prerequisite"] == "P2" and out["rule"] == "prereq#1", out
        before = client.get(f"/api/students/{sid}", headers=prof).json()
        r = client.post("/api/students/me/attempts", headers=tom, json={
            "activity": out["activity"], "input_mode": "final", "final_answer": "1000"})
        assert r.status_code == 201, r.text
        after = client.get(f"/api/students/{sid}", headers=prof).json()
        assert {c: v["state"] for c, v in after["mastery"].items()} == \
               {c: v["state"] for c, v in before["mastery"].items()}
        assert len(after["diagnostics"]) == len(before["diagnostics"])
        out2 = nxt()
        assert out2["kind"] == "prerequisite" and out2["prerequisite"] == "P2" and out2["rule"] == "prereq#2", out2
        mine = client.get("/api/students/me/next", headers=tom).json()
        assert "prerequisite" not in mine and "P2" not in mine["why"]
    finally:
        with session_factory(seeded_db)() as db:
            reset_demo(db, DATA_DIR)
