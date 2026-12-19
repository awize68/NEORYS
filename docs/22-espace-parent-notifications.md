# 22. Espace Vie de classe, lot VC1 : comptes parents et notifications

Premier lot de l'espace « Vie de classe » (cadrage du 18 décembre 2026). Il ouvre NEORYS aux familles :
un compte parent, le consentement à la première connexion, les notes de l'enfant (avec la moyenne de la classe si l'établissement l'active),
l'avancement du parcours de révision avec le tuteur, et des notifications dans l'application et par e-mail.

## Ce que voit chacun

- **Parent** : menu **Mes enfants** (`/famille`). Pour chaque enfant : ses notes, la moyenne de la classe si l'établissement l'active, et,
  sous le seuil du pays, l'avancement du parcours de révision (« 3 étapes sur 6 », « Révision terminée »).
  Le parent ne voit ni les indices ni les réponses de l'enfant, et sa visite ne marque pas le parcours comme
  commencé. Avant tout, il accepte la charte et donne son consentement, enfant par enfant.
  La cloche 🔔 de l'en-tête mène aux notifications et au choix des e-mails ; son nom mène à **Mon compte**, où il
  remplace son code par son propre mot de passe.
- **Élève** : la même cloche ; une nouvelle note lui est annoncée avec le lien vers « Ta note ».
- **Responsable** : Outils → Mon établissement → Personnes. Chaque élève a un bouton **Parents (n)** : relier un
  parent (nom, lien de parenté, e-mail et téléphone, tous deux obligatoires), voir le consentement, retirer un lien.
  L'onglet **Parents** liste les comptes parents. L'import CSV reconnaît les colonnes des parents.

## Règles

- **Un compte par parent**, quel que soit le nombre d'enfants : l'e-mail sert d'identifiant. Relier la même adresse
  à un second enfant réutilise le compte, sans nouveau code.
- **Code de première connexion** : affiché une seule fois sur la carte imprimable et, si un SMTP est configuré,
  envoyé tout de suite par e-mail. Il n'est jamais enregistré en clair.
- **Rien n'est visible avant le consentement** (`guardianship.consent_at`).
- **Moyenne de la classe** masquée par défaut ; l'établissement peut l'afficher avec le réglage `grades.class_average` (faux par défaut depuis le tableau de bord, doc 23) ; **rang** non affiché
  (`grades.show_rank`, faux par défaut, à décider avec chaque établissement).
- **Notifications** : toujours visibles dans l'application. L'e-mail part dans la langue du destinataire (français,
  anglais, arabe), sauf si la personne l'a coupé pour ce type d'événement. Pendant les heures calmes
  (`notifications.quiet_hours`, défaut 20:00 → 07:00, heure de l'établissement `institution.timezone`) et les jours de
  repos (`notifications.rest_days`, 1 = lundi … 7 = dimanche), il attend la fin de la période.
- **Événements** : nouvelle note (lue dans Moodle aujourd'hui, saisie dans NEORYS au lot VC2) pour l'élève et ses
  parents ; parcours de révision terminé pour les parents.
- **Cloisonnement** : `guardianship` et `notification` portent l'établissement et sont sous RLS dès leur création.
- **Profil légal du pays** (`legal.yaml`) : âge de la majorité, accès des parents aux notes d'un élève majeur et durées
  de conservation par type de donnée (`retention`). Ces valeurs restent `to_confirm` tant qu'un juriste du pays ne les
  a pas validées.

## Import CSV : colonnes des parents

Deux parents par ligne d'élève. Intitulés reconnus (accents et casse indifférents), par exemple :

| Champ | Intitulés |
| --- | --- |
| Nom du parent 1 | `Parent 1`, `Responsable 1`, `Guardian 1` |
| E-mail du parent 1 | `Email parent 1`, `E-mail parent 1`, `Courriel parent 1`, `Parent 1 email` |
| Téléphone du parent 1 | `Téléphone parent 1`, `Tel parent 1`, `Portable parent 1`, `Parent 1 phone` |

Même chose avec `2` pour le second parent. Une ligne dont l'e-mail ou le téléphone est invalide est signalée dans
l'aperçu, sans bloquer le reste. Les cartes des nouveaux parents s'ajoutent aux cartes à imprimer.

## Installation sur un serveur existant

Le lot ajoute la migration `0022` (tables `guardianship`, `notification`, `notification_pref`, colonne
`app_user.phone`, rôle `parent`) et la dépendance Python `tzdata`.

### Avec Docker Compose

```bash
cd /opt/NEORYS
git pull
docker compose up -d --build backend frontend   # installe tzdata, applique la migration 0022 au démarrage
docker compose exec backend python -m app.cli check-rls   # doit toujours afficher « RLS ACTIVE »
```

### Sans Docker (scripts/setup-ubuntu.sh)

```bash
cd /opt/NEORYS && git pull
cd backend && pip install -r requirements.txt
alembic upgrade head
python -m app.cli ensure-app-role      # droits du compte applicatif sur les trois nouvelles tables
cd ../frontend && npm ci && npm run build
# puis redémarrez le backend (uvicorn) comme d'habitude
```

### Fuseau horaire de l'établissement

Les heures calmes se calculent à l'heure de l'établissement. Renseignez-la une fois (exemple pour le Maroc) :

```bash
docker compose exec db psql -U neorys -c "UPDATE institution SET timezone = 'Africa/Casablanca';"
```

Sans fuseau, NEORYS compte en UTC.

### E-mails (facultatif, à négocier avec l'établissement)

Sans SMTP, tout fonctionne : les notifications restent dans l'application et le responsable imprime les cartes
des parents. Pour envoyer les e-mails, ajoutez dans `backend/.env` (voir `backend/.env.example`) l'adresse d'envoi
de l'établissement et son serveur de messagerie, ou un relais SMTP :

```
NEORYS_PUBLIC_URL=https://neorys.mon-ecole.ma
NEORYS_SMTP_HOST=smtp.mon-ecole.ma
NEORYS_SMTP_PORT=587
NEORYS_SMTP_SECURITY=starttls        # ssl pour le port 465, none pour un relais local
NEORYS_SMTP_USERNAME=vie-de-classe@mon-ecole.ma
NEORYS_SMTP_PASSWORD=...
NEORYS_SMTP_FROM=Collège Atlas <vie-de-classe@mon-ecole.ma>
```

Redémarrez le backend, puis vérifiez l'envoi :

```bash
docker compose exec backend python -m app.cli notify-test vous@exemple.com
```

Le serveur envoie lui-même les e-mails en attente toutes les 60 secondes (`NEORYS_NOTIFY_INTERVAL_SECONDS`). Si vous
préférez un cron, mettez cette valeur à `0` et lancez `python -m app.cli notify-send` toutes les 5 minutes.
`NEORYS_PUBLIC_URL` sert aux liens des e-mails : sans elle, les e-mails partent sans lien.

## Essayer avec la démo

```bash
python -m app.cli demo-moodle --tool-url http://IP:5173   # des notes : Inès 7/20 et 12/20, Tom, Sami
python -m app.cli demo-parents                            # parents d'Inès, de Tom et de Sami
```

Comptes (mot de passe `demo`) :

| Parent | Enfant | État |
| --- | --- | --- |
| `samira.benali@exemple.ma` | Inès | consentement donné |
| `karim.benali@exemple.ma` | Inès | consentement à donner (écran de la charte) |
| `julie.martin@exemple.fr` | Tom | consentement donné |
| `youssef.alaoui@exemple.ma` | Sami | consentement donné |

## API

- Parent : `GET /api/parent/children`, `POST /api/parent/children/{id}/consent`, `GET /api/parent/children/{id}`.
- Notifications (tout compte) : `GET /api/notifications`, `POST /api/notifications/{id}/read`,
  `POST /api/notifications/read-all`, `GET|PUT /api/notifications/prefs`.
- Compte : `POST /api/auth/me/password {current, new}`.
- Responsable (`guardians.manage`) : `GET|POST /api/administration/students/{id}/guardians`,
  `DELETE /api/administration/guardians/{id}`.

## Reste à faire (lots suivants)

- Notification sur le téléphone (application installée) : demande le HTTPS, donc un nom de domaine.
- SMS (téléphone déjà collecté) : avec un opérateur du pays, négocié avec l'établissement.
- Saisie des notes dans NEORYS (VC2), cahier de textes (VC3), carnet de liaison (VC4).
