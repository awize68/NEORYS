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
- **PostgreSQL n'applique pas la RLS au propriétaire des tables ni à un superutilisateur.** On utilise donc deux
  comptes : le **propriétaire** (`NEORYS_MIGRATION_DATABASE_URL`, migrations) et le **compte applicatif**
  (`NEORYS_DATABASE_URL`, par défaut `neorys_app`, sans privilège particulier).
  `python -m app.cli ensure-app-role` crée ou met à jour le compte applicatif (mot de passe lu dans
  `NEORYS_DATABASE_URL`) et lui donne les droits sur les tables actuelles et futures ; c'est idempotent.
  `python -m app.cli check-rls` indique si la RLS s'applique bien au compte de l'application.
  Avec Docker Compose, le backend le fait seul au démarrage (`docker-entrypoint.sh`).

### Mise en place sur un serveur existant (Docker Compose)

```bash
cd /opt/NEORYS
git pull
# Mot de passe du compte applicatif (à générer une fois) :
echo "NEORYS_APP_DB_PASSWORD=$(openssl rand -hex 24)" >> .env
docker compose up -d --build backend      # migrations, création du compte neorys_app, démarrage
docker compose exec backend python -m app.cli check-rls   # doit afficher « RLS ACTIVE »
```

### Mise en place sans Docker (scripts/setup-ubuntu.sh)

Dans `backend/.env`, remplacer `NEORYS_DATABASE_URL` par le compte applicatif et ajouter le propriétaire :

```
NEORYS_DATABASE_URL=postgresql+psycopg://neorys_app:MOT_DE_PASSE@localhost:5432/neorys
NEORYS_MIGRATION_DATABASE_URL=postgresql+psycopg://neorys:neorys@localhost:5432/neorys
```

puis `cd backend && alembic upgrade head && python -m app.cli ensure-app-role && python -m app.cli check-rls`,
et redémarrer le service.

- Le contrôle d'accès applicatif (`app/auth/deps.py`) reste en place ; la RLS est une seconde barrière.
- Les tables de traces et de profils (`learning_event`, `evidence`…) n'ont pas encore de colonne
  d'établissement : elles seront cloisonnées avec la synchronisation hors connexion (lot S5).

## Limites connues de ce lot

- Les écrans enseignant listent encore les cours par `course.teacher_id` ; un co-enseignant inscrit dans
  `course_teacher` accède au cours (`can_access_course`) mais ne le voit pas encore dans sa liste (lot S2).
- Pas encore d'écran ni d'API d'administration : c'est le lot S1.
