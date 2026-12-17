"""Module Administration (lot S1) : monter un établissement sans ENT, à partir d'un tableur."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.services.administration import parse_csv, suggest_mapping


@pytest.fixture(scope="module")
def client(seeded_db):
    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo

    yield TestClient(app)
    with session_factory(seeded_db)() as db:  # les tests écrivent : on remet la démonstration en état
        reset_demo(db)


def login(client, username, password="demo"):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_headers_are_recognised_in_several_languages():
    assert suggest_mapping(["Nom", "Prénom", "Classe", "Matricule"]) == \
        {"last_name": 0, "first_name": 1, "group": 2, "external_id": 3}
    assert suggest_mapping(["Full name", "Form", "Student ID"]) == {"full_name": 0, "group": 1, "external_id": 2}
    assert suggest_mapping(["Apellidos", "Nombre", "Curso"])["group"] == 2
    assert parse_csv("﻿Nom;Prénom\nDiallo;Awa\n")[1] == [["Diallo", "Awa"]]


def test_school_admin_builds_a_school_from_scratch(client):
    admin = login(client, "admin")
    ov = client.get("/api/administration", headers=admin).json()
    assert ov["institution"]["code"] == "INST-DEMO" and ov["subjects"]
    assert ov["settings"]["subjects.catalog"]["source"] == "pack:generic@1.0"  # pack générique (S4)

    r = client.post("/api/administration/years", headers=admin,
                    json={"code": "2027-2028", "label": "Année 2027-2028", "activate": False})
    assert r.status_code == 200
    g = client.post("/api/administration/groups", headers=admin, json={"label": "CM2 B", "level": "CM2"}).json()
    t1 = client.post("/api/administration/users", headers=admin,
                     json={"display_name": "Aminata Diop", "role": "teacher"}).json()
    t2 = client.post("/api/administration/users", headers=admin,
                     json={"display_name": "Kofi Mensah", "role": "teacher"}).json()
    s = client.post("/api/administration/users", headers=admin,
                    json={"display_name": "Awa Ndiaye", "role": "student", "group_id": g["id"]}).json()
    assert s["group"] == "CM2 B" and len(s["code"]) == 6 and s["username"] == "awa.ndiaye"

    c = client.post("/api/administration/courses", headers=admin,
                    json={"group_id": g["id"], "discipline": "mathematiques",
                          "teacher_ids": [t1["user_id"], t2["user_id"]]})
    assert c.status_code == 200, c.text
    # Le co-enseignant voit le cours ; l'élève se connecte avec son code et voit aussi le cours.
    me = client.get("/api/auth/me", headers=login(client, t2["username"], t2["code"])).json()
    assert [x["code"] for x in me["courses"]] == [c.json()["code"]]
    me = client.get("/api/auth/me", headers=login(client, s["username"], s["code"])).json()
    assert [x["code"] for x in me["courses"]] == [c.json()["code"]]
    again = client.post("/api/administration/courses", headers=admin,
                        json={"group_id": g["id"], "discipline": "mathematiques"})
    assert again.status_code == 422

    # L'enseignante réinitialise le code de son élève, pas celui d'un élève d'une autre classe.
    prof = login(client, t1["username"], t1["code"])
    new = client.post(f"/api/administration/users/{s['user_id']}/reset-code", headers=prof).json()
    assert new["code"] != s["code"]
    login(client, s["username"], new["code"])
    ines = next(u for u in ov["users"] if u["username"] == "ines")
    assert client.post(f"/api/administration/users/{ines['id']}/reset-code", headers=prof).status_code == 403


def test_teachers_and_students_cannot_administer(client):
    for u in ("martin", "ines"):
        assert client.get("/api/administration", headers=login(client, u)).status_code == 403


def test_subject_catalogue_is_a_school_setting(client):
    admin = login(client, "admin")
    r = client.put("/api/administration/subjects", headers=admin,
                   json={"catalog": [{"code": "mathematiques", "label": "Maths"}, {"code": "wolof", "label": "Wolof"}]})
    assert r.status_code == 200
    ov = client.get("/api/administration", headers=admin).json()
    assert [s["code"] for s in ov["subjects"]] == ["mathematiques", "wolof"]
    assert ov["settings"]["subjects.catalog"]["source"].startswith("institution:")


def test_csv_import_creates_accounts_and_classes_then_updates_on_reimport(client):
    admin = login(client, "admin")
    csv_fr = "Matricule;Nom;Prénom;Classe;Niveau\nM001;Diallo;Fatou;6e C;6e\nM002;Ba;Moussa;6e C;6e\n" \
             "M003;Sow;Mariama;5e A;5e\n;;;;\n"
    prev = client.post("/api/administration/import/preview", headers=admin, json={"content": csv_fr}).json()
    assert prev["total"] == 3 and prev["to_create"] == 3 and prev["mapping"]["group"] == 3
    assert not any(g["label"] == "6e C" for g in client.get("/api/administration", headers=admin).json()["groups"])

    rep = client.post("/api/administration/import", headers=admin, json={"content": csv_fr}).json()
    assert len(rep["created"]) == 3 and sorted(rep["groups_created"]) == ["5e A", "6e C"]
    fatou = rep["created"][0]
    assert fatou["display_name"] == "Fatou Diallo" and fatou["group"] == "6e C"
    login(client, fatou["username"], fatou["code"])
    groups = {g["label"]: g for g in client.get("/api/administration", headers=admin).json()["groups"]}
    assert groups["6e C"]["students"] == 2 and groups["6e C"]["level"] == "6e"

    # Même fichier, nom corrigé : mise à jour par le matricule, aucun doublon.
    rep2 = client.post("/api/administration/import", headers=admin,
                       json={"content": csv_fr.replace("Fatou", "Fatoumata")}).json()
    assert rep2["created"] == [] and rep2["updated"] == 3

    csv_en = "Full name,Form,Role\nJohn Okafor,JSS 1,teacher\nAda Eze,JSS 1,student\n"
    rep3 = client.post("/api/administration/import", headers=admin, json={"content": csv_en}).json()
    assert [c["role"] for c in rep3["created"]] == ["teacher", "student"]
    bad = client.post("/api/administration/import", headers=admin, json={"content": "Classe\n6e\n"})
    assert bad.status_code == 422


def test_levels_give_each_class_one_folder_per_subject(client):
    admin = login(client, "admin")
    client.put("/api/administration/subjects", headers=admin, json={"catalog": [
        {"code": "mathematiques", "label": "Mathématiques"}, {"code": "svt", "label": "SVT"},
        {"code": "francais", "label": "Français"}]})
    r = client.put("/api/administration/levels", headers=admin, json={"catalog": [
        {"code": "6e", "label": "Sixième", "subjects": ["mathematiques", "svt", "inconnue"]}]})
    assert r.json()["levels"][0]["subjects"] == ["mathematiques", "svt"]
    g = client.post("/api/administration/groups", headers=admin, json={"label": "6e Z", "level": "6e"}).json()

    def folders():
        ov = client.get("/api/administration", headers=admin).json()
        return sorted(c["discipline"] for c in ov["courses"] if c["group_id"] == g["id"])

    assert folders() == ["mathematiques", "svt"]
    # Une matière ajoutée au niveau : le dossier arrive dans les classes existantes, sans doublon.
    client.put("/api/administration/levels", headers=admin, json={"catalog": [
        {"code": "6e", "label": "Sixième", "subjects": ["mathematiques", "svt", "francais"]},
        {"code": "5e", "label": "Cinquième", "subjects": ["mathematiques"]}]})
    assert folders() == ["francais", "mathematiques", "svt"]
    # Une cohorte sans niveau, affectée ensuite.
    g2 = client.post("/api/administration/groups", headers=admin, json={"label": "5e Z"}).json()
    r = client.put(f"/api/administration/groups/{g2['id']}/level", headers=admin, json={"level": "5e"})
    assert r.json()["folders_created"] == ["Mathématiques — 5e Z"]
    assert client.put(f"/api/administration/groups/{g2['id']}/level", headers=admin,
                      json={"level": "CP"}).status_code == 422
    # L'élève voit ses dossiers ; l'enseignant affecté voit son dossier sous le bon niveau.
    s = client.post("/api/administration/users", headers=admin,
                    json={"display_name": "Lina Haddad", "role": "student", "group_id": g["id"]}).json()
    t = client.post("/api/administration/users", headers=admin,
                    json={"display_name": "Omar Saidi", "role": "teacher"}).json()
    svt = next(c for c in client.get("/api/administration", headers=admin).json()["courses"]
               if c["group_id"] == g["id"] and c["discipline"] == "svt")
    client.put(f"/api/administration/courses/{svt['id']}/teachers", headers=admin, json={"teacher_ids": [t["user_id"]]})
    home = client.get("/api/home", headers=login(client, s["username"], s["code"])).json()
    assert sorted(x["subject"]["label"] for x in home["subjects"]) == ["Français", "Mathématiques", "SVT"]
    card = client.get("/api/home", headers=login(client, t["username"], t["code"])).json()["classes"][0]
    assert card["level"]["label"] == "Sixième" and card["subject"]["label"] == "SVT"


def test_school_name_can_be_edited_and_is_shown_to_users(client):
    admin = login(client, "admin")
    assert client.patch("/api/administration/institution", headers=admin, json={"name": "Lycée Ibn Khaldoun"}).json() \
        == {"name": "Lycée Ibn Khaldoun"}
    assert client.get("/api/auth/me", headers=login(client, "ines")).json()["institution"] == "Lycée Ibn Khaldoun"
    assert client.patch("/api/administration/institution", headers=login(client, "martin"),
                        json={"name": "X Y"}).status_code == 403
