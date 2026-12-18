# 26. Absences et retards (espace Vie de classe)

Ce lot couvre l'appel en classe, l'information immédiate des parents, la justification par la famille et la décision de la vie scolaire.

## Le circuit

1. **Le professeur fait l'appel** (menu « Faire l'appel », `/appel`).
   - Il choisit la classe, le jour et l'heure de début du cours. Les élèves sont présents par défaut : il marque seulement les absents et les retards (avec les minutes, facultatives).
   - Refaire l'appel du même cours (même jour, même heure) corrige le précédent.
   - Un professeur peut faire ou corriger un appel jusqu'à **7 jours** après le cours. Au-delà, seule la vie scolaire peut le corriger. On ne fait pas l'appel d'un cours à venir.
2. **Les parents sont prévenus aussitôt**, dans leur langue.
   - Notification dans NEORYS et e-mail (type `attendance.absent` ou `attendance.late`). Ces e-mails ne peuvent pas être coupés par le parent, contrairement aux e-mails de notes.
   - Un même état n'est annoncé qu'une fois : réenregistrer l'appel ne renvoie rien.
   - Si une absence est corrigée en « présent », les parents reçoivent un message d'annulation (`attendance.corrected`).
   - Tous les parents rattachés à l'élève sont prévenus, même ceux qui n'ont pas encore donné leur accord de suivi.
   - **SMS d'absence** : seulement si l'établissement l'a activé et qu'un opérateur est configuré (voir plus bas). Le statut d'envoi est gardé sur chaque absence.
3. **Le parent justifie** (menu « Vie scolaire », `/vie-scolaire`) : motif (maladie, rendez-vous médical, raison familiale, problème de transport, autre) et message facultatif. La justification passe « en attente ». Il faut avoir donné l'accord de suivi pour voir cette page, comme pour le relevé de notes.
4. **La vie scolaire décide** (compte administrateur de l'établissement, droit `attendance.manage`, page `/vie-scolaire`).
   - Liste des justifications à traiter : accepter ou refuser, avec un message facultatif aux parents. Les parents sont prévenus (`attendance.reviewed`).
   - Absences et retards d'un jour choisi, avec le nombre d'appels faits.
   - Elle peut justifier elle-même pour la famille (mot papier, appel téléphonique), et faire ou corriger l'appel de n'importe quelle classe.
5. **L'élève** voit ses absences et retards, et leur état de justification (`/vie-scolaire`).

Les tuiles « Vie scolaire » de l'accueil (élève, parent, administration) et « Faire l'appel » (professeur) mènent à ces pages. Rien n'est comparé entre élèves.

## Réglages de l'établissement

Dans « Mon établissement », carte « Ce que voient les familles » :

| Réglage | Défaut | Effet |
|---|---|---|
| `attendance.notify_parents` | activé | Prévenir les parents dès l'appel (notification + e-mail) |
| `attendance.sms` | désactivé | Envoyer aussi un SMS en cas d'absence |

## Installation

Aucune dépendance nouvelle.

```bash
cd backend
alembic upgrade head           # migration 0024 : tables attendance_call et attendance_record (RLS par établissement),
                               # nouveaux types de notification
```

### SMS (facultatif)

L'opérateur SMS est à négocier avec chaque établissement : rien n'est codé en dur. Dans `backend/.env` :

```bash
NEORYS_SMS_PROVIDER=http       # none (défaut) | log (journal, pour les essais) | http
NEORYS_SMS_HTTP_URL=https://passerelle-sms.operateur.ma/api/send
NEORYS_SMS_HTTP_TOKEN=...      # envoyé en en-tête Authorization: Bearer
NEORYS_SMS_SENDER=COLLEGE
```

Le mode `http` envoie `POST` en JSON `{"to": "+212600000001", "text": "...", "sender": "COLLEGE"}`. Si l'opérateur attend un autre format, il suffit d'adapter `backend/app/services/sms.py` (fonction `_http`). Puis cocher « Envoyer aussi un SMS » dans « Mon établissement ». Le numéro utilisé est le téléphone du parent, obligatoire à la création de son compte.

## Démo

```bash
cd backend
python -m app.cli seed-demo
python -m app.cli demo-moodle && python -m app.cli demo-parents   # parents d'Inès, Tom et Sami
python -m app.cli demo-absences                                   # quelques appels de la 3e A ces derniers jours
```

`demo-absences` peut être relancé sans doublon. Il crée :

- Inès absente il y a 4 jours (justifiée par sa mère, en attente) et hier (à justifier) ;
- Tom en retard de 10 minutes hier ;
- Sami absent il y a 3 jours (justification acceptée par la vie scolaire).

Comptes (mot de passe `demo`) : `martin` (professeure, fait l'appel), `admin` (vie scolaire), `samira.benali@exemple.ma` (mère d'Inès), `ines` (élève).

## Tester

```bash
cd backend
python -m pytest tests/test_attendance.py -q
```

Les tests vérifient :

- un appel prévient les bons parents une seule fois, en français ou en anglais ; une correction envoie l'annulation ;
- les limites du professeur : pas de cours à venir, 7 jours au plus, seulement ses classes, heure valide ;
- la justification par le parent (accord de suivi exigé, pas pour l'enfant d'un autre) et la décision de la vie scolaire, avec la notification ;
- le SMS ne part que si le réglage est activé ; le numéro est nettoyé ;
- les données de démo ne se dupliquent pas.

À la main : se connecter en `martin`, « Faire l'appel », marquer un absent, enregistrer. Se connecter en `samira.benali@exemple.ma` : la notification est là, et l'absence se justifie dans « Vie scolaire ». Se connecter en `admin` : la justification apparaît dans « Justifications à traiter ».

## Fichiers

- Backend :
  - `app/models/attendance.py` ;
  - `alembic/versions/20261218_0024_attendance.py` ;
  - `app/services/attendance.py`, `app/services/sms.py`, `app/services/demo_attendance.py` ;
  - `app/api/attendance.py` ;
  - textes des notifications dans `app/services/notifications.py` et `app/i18n/catalog.py`.
- Frontend : `src/pages/VieScolaire.tsx` (appel, parent, élève, vie scolaire, tuile de l'accueil).
