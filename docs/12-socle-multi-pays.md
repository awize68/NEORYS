# 12 — Socle multi-pays (lot S0)

Référence : document de référence v1.3, section 20. Ce lot pose les fondations ; il ne produit aucun contenu
disciplinaire ni pack pays (décision D32 : priorité au socle).

## Hiérarchie

`country` → `organization` (arborescente : ministère, région, réseau, ONG…) → `institution` → `school_year`
→ `student_group` (classe ou cohorte, avec `level`) → `course` (enseignement classe × matière, enseignants
dans `course_teacher`) → packs chapitres.

- `institution.type` est libre (défini par le pack pays) ; plus de liste figée « collège / lycée ».
- `country.pack_code` vide : pack générique (niveaux CITE 0 à 8), en attendant le pack du pays.

## Identifiants externes

`external_ref (system, object_type, object_id, scope_id, value)` remplace les colonnes propres à un système.
L'UAI (`uai`) et le code de classe de l'ENT (`ent:div`, unique dans un établissement) y ont été déplacés par la
migration 0011. Un nouveau système (code national, RosarioSIS, OneRoster) n'exige aucune migration.
API : `app/tenancy/refs.py`.

## Rôles sur périmètre

`role_assignment (user_id, role, scope_type, scope_key)` ; périmètres : plateforme, pays, organisation,
établissement, classe, cours. Les droits nommés sont dans `app/tenancy/permissions.py` (`ROLE_PERMISSIONS`).
Le code vérifie un droit : `has_permission(db, user, "users.import", institution_id=...)` ou la dépendance
FastAPI `require_permission("users.import")`. Un rôle d'organisation couvre ses sous-organisations ; un rôle sur
une classe ne donne aucun droit sur l'établissement.

`app_user.role` (admin, teacher, student) reste le rôle principal utilisé par les écrans actuels. La migration a
donné à chaque compte le rôle équivalent : admin sans établissement → `platform_admin`, admin d'un établissement
→ `school_admin`, teacher → `teacher`, student → `student`. Les comptes créés par l'ENT et par l'amorçage le
reçoivent aussi.

## Réglages en cascade

`setting (scope_type, scope_key, key, value, locked)`. Ordre : plateforme → pays → organisations (racine vers
feuille) → établissement → classe. Un réglage verrouillé ne peut plus être remplacé plus bas ; `put` refuse.
Les clés connues et leurs valeurs par défaut sont dans `app/tenancy/settings.py` (`REGISTRY`) ; une clé inconnue
est refusée. `resolve_all` renvoie pour chaque clé sa valeur, le niveau qui la fournit et le verrou éventuel.
L'ancien champ `institution.settings` a été repris dans cette table.

## Cloisonnement par établissement (RLS)

Les tables `institution`, `school_year`, `student_group`, `course` et `app_user` ont une politique
`tenant_isolation` : une ligne n'est visible que si son établissement figure dans `neorys.scope`.

- Chaque transaction pose `neorys.scope` (`app/tenancy/rls.py`) : `*` par défaut (amorçage, CLI, connexion),
  puis, dès que `current_user` a identifié le compte, la liste de ses établissements.
- Sans `neorys.scope`, aucune ligne n'est visible.
- **PostgreSQL n'applique pas la RLS au propriétaire des tables ni à un superutilisateur.** En développement
  (Docker Compose, compte `neorys` propriétaire), elle est donc inactive. En production, les migrations tournent
  avec le compte propriétaire et l'application se connecte avec un rôle dédié, par exemple :

  ```sql
  CREATE ROLE neorys_app LOGIN PASSWORD '…' NOSUPERUSER NOBYPASSRLS;
  GRANT USAGE ON SCHEMA public TO neorys_app;
  GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO neorys_app;
  GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO neorys_app;
  ```

- Le contrôle d'accès applicatif (`app/auth/deps.py`) reste en place ; la RLS est une seconde barrière.
- Les tables de traces et de profils (`learning_event`, `evidence`…) n'ont pas encore de colonne
  d'établissement : elles seront cloisonnées avec la synchronisation hors connexion (lot S5).

## Limites connues de ce lot

- Les écrans enseignant listent encore les cours par `course.teacher_id` ; un co-enseignant inscrit dans
  `course_teacher` accède au cours (`can_access_course`) mais ne le voit pas encore dans sa liste (lot S2).
- Pas encore d'écran ni d'API d'administration : c'est le lot S1.
