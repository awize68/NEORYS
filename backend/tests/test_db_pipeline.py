"""Base de données : migrations, chargeur de pack, recalcul persistant du scénario."""
from __future__ import annotations

import shutil

import yaml
from sqlalchemy import func, select

from app import models as m
from app.packs.loader import load_pack, pack_from_db
from tests.conftest import PACK_DIR


def test_pack_round_trip_through_database(db, pack):
    """YAML -> base -> domaine redonne le même référentiel (le cœur peut travailler depuis la base)."""
    from_db = pack_from_db(db, pack.manifest.id)
    for attr in ("competencies", "misconceptions", "interventions", "prerequisites", "concepts"):
        assert getattr(from_db, attr).keys() == getattr(pack, attr).keys(), attr
    for code, a in pack.activities.items():
        b = from_db.activities[code]
        assert (b.math, b.expected, b.worked_solution, b.discriminates, b.role) == \
               (a.math, a.expected, a.worked_solution, a.discriminates, a.role), code
        assert [c.model_dump() for c in b.competencies] == [c.model_dump() for c in a.competencies]
        assert b.prerequisite == a.prerequisite, code
    for code, p in pack.prerequisites.items():
        assert (from_db.prerequisites[code].level, from_db.prerequisites[code].capsule) == (p.level, p.capsule)
    for code, mi in pack.misconceptions.items():
        assert [d.model_dump(exclude_none=True) for d in from_db.misconceptions[code].detectors] == \
               [d.model_dump(exclude_none=True) for d in mi.detectors]
    assert from_db.items.keys() == pack.items.keys()
    assert from_db.policy == pack.policy


def test_persisted_mastery_matches_expected_states(db, expected_states):
    rows = db.execute(
        select(m.User.code, m.LearningSession.code, m.Competency.code, m.CompetencyMasteryHistory.state)
        .join(m.StudentProfile, m.StudentProfile.id == m.CompetencyMasteryHistory.profile_id)
        .join(m.User, m.User.id == m.StudentProfile.student_id)
        .join(m.LearningSession, m.LearningSession.id == m.CompetencyMasteryHistory.session_id)
        .join(m.Competency, m.Competency.id == m.CompetencyMasteryHistory.competency_id)).all()
    got: dict = {}
    for student, sess, comp, state in rows:
        got.setdefault(student, {}).setdefault(sess, {})[comp] = state
    for student, sessions in expected_states.items():
        for sess, snap in sessions.items():
            assert got[student][sess] == snap["mastery"], f"{student} {sess}"


def test_persisted_diagnostics_and_decisions(db):
    def diag(student, mis):
        return db.scalar(select(m.Diagnostic).join(m.User, m.User.id == m.Diagnostic.student_id)
                         .join(m.Misconception, m.Misconception.id == m.Diagnostic.misconception_id)
                         .where(m.User.code == student, m.Misconception.code == mis))

    assert diag("U-S-A", "M01").status == "resolved"
    assert diag("U-S-B", "M02").status == "resolved"
    assert diag("U-S-C", "M05").status == "rejected"
    # M07 : E14 (entraînement) réussi ne suffit pas ; la vérification E16 l'écarte en séance 4.
    assert diag("U-S-A", "M07").status == "rejected"
    e14 = db.scalar(select(m.Recommendation).join(m.Activity, m.Activity.id == m.Recommendation.activity_id)
                    .where(m.Activity.code == "E14"))
    e16 = db.scalar(select(m.Recommendation).join(m.Activity, m.Activity.id == m.Recommendation.activity_id)
                    .where(m.Activity.code == "E16"))
    assert e14.status == "completed" and e16.status == "completed"
    # Inès : l'intervention I01 a été proposée, présentée, puis terminée avec succès.
    r = db.scalar(select(m.Recommendation).join(m.Intervention, m.Intervention.id == m.Recommendation.intervention_id)
                  .where(m.Intervention.code == "I01"))
    assert r.status == "completed" and r.policy_rule == "tutor_policy#2"
    linked = db.scalars(select(m.LearningEvent.code).where(m.LearningEvent.recommendation_id == r.id)).all()
    assert sorted(linked) == ["LE-A-07", "LE-A-08", "LE-A-09", "LE-A-10"]


def test_every_event_has_analysis_and_evidence_references_policy(db, demo):
    n_events = db.scalar(select(func.count()).select_from(m.LearningEvent))
    n_analysed = db.scalar(select(func.count(func.distinct(m.ResponseAnalysis.event_id))))
    assert n_events == n_analysed == len(demo.raw_events())
    assert db.scalar(select(func.count()).select_from(m.Evidence).where(m.Evidence.policy_version != 2)) == 0


def test_pack_reload_versions_and_to_review(db, tmp_path):
    """Recharger sans changement ne crée aucune version ; modifier versionne ; retirer met « à réviser »."""
    same = load_pack(db, PACK_DIR)
    assert same.created == {} and same.updated == {} and same.to_review == {}

    dst = tmp_path / "pack"
    shutil.copytree(PACK_DIR, dst)
    comp_file = dst / "competencies.yaml"
    data = yaml.safe_load(comp_file.read_text(encoding="utf-8"))
    data["competencies"][3]["label"] = "Gérer les signes et les opérations inverses"  # C4 corrigée
    comp_file.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    act_file = dst / "activities.yaml"
    acts = yaml.safe_load(act_file.read_text(encoding="utf-8"))
    acts["activities"] = [a for a in acts["activities"] if a["id"] != "E07"]  # E07 retirée
    for i in yaml.safe_load((dst / "interventions.yaml").read_text(encoding="utf-8"))["interventions"]:
        assert "E07" not in i["activities"] + i["verification"]
    act_file.write_text(yaml.safe_dump(acts, allow_unicode=True, sort_keys=False), encoding="utf-8")

    rep = load_pack(db, dst)
    assert rep.updated == {"competency": 1}
    assert rep.to_review == {"activity": 1}
    c4 = db.scalar(select(m.Competency).where(m.Competency.code == "C4"))
    assert c4.version == 2 and c4.label.startswith("Gérer")
    revisions = db.scalars(select(m.ContentRevision.version).where(m.ContentRevision.object_id == c4.id)).all()
    assert sorted(revisions) == [1, 2]
    e07 = db.scalar(select(m.Activity).where(m.Activity.code == "E07"))
    assert e07.validation_status == "to_review"
    db.rollback()
