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
    assert prof["activity"] == out["activity"] and prof["rule"].startswith(("progress", "tutor_policy"))


def test_nothing_new_to_work_on_still_offers_a_playable_exercise(pack):
    from app.core.recommender import playable

    # cas d'Inès : C6 en cours mais ses exercices faisables sont faits ; on ne la laisse pas sans exercice
    mastery = {c: "mastered" for c in pack.competencies} | {"C6": "in_progress", "C7": "not_observed"}
    step = next_step(pack, mastery, {"E13", "E14", "E16", "E09"})
    assert step.activity and playable(pack.activities[step.activity])
    assert step.rule in ("progress#1", "progress#more") and "C" not in step.student_message.split("«")[0]
