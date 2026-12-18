# 23. Tableau de bord « Vie de classe »

Ce lot change la présentation globale de NEORYS. L'organisation suit celle d'un espace « vie scolaire » classique : un menu à gauche et un accueil en tuiles. Les écrans NEORYS existants ne changent pas. Ils sont rangés dans une rubrique « NEORYS » du menu.

Le lot ne reprend ni le nom, ni le logo, ni les couleurs, ni les visuels d'un produit existant.

## Ce qui change

### Menu latéral

Le menu est à gauche sur ordinateur. Sur téléphone, il s'ouvre avec le bouton ☰ en haut. En arabe, il passe à droite.

| Rubrique | Élève | Parent | Enseignant | Administration |
|---|---|---|---|---|
| **Vie de classe** | Accueil, Vie scolaire, Notes, Emploi du temps, Cahier de textes, Messagerie, Documents, Notifications | idem | idem (Documents mène aux ressources de la classe) | idem |
| **NEORYS** | Ma classe, Mon parcours, M'exercer, Préparer l'examen, Hors connexion | Révision avec le tuteur | Mes classes, Suivre la classe, Préparer un chapitre, À valider | idem enseignant |
| **Administration** | – | – | – | Mon établissement, Annales, Moodle, Administration |
| **Outils** | – | – | Référentiel, Reformulations, Analyser une réponse | idem |

Les rubriques qui arrivent dans les lots suivants portent l'étiquette « bientôt ». Elles ouvrent une page d'attente (`/bientot/<rubrique>`) qui annonce leur lot :

| Rubrique | Lot |
|---|---|
| Cahier de textes / Travail à faire, Documents | VC3 |
| Messagerie (carnet de liaison) | VC4 |
| Emploi du temps | VC5 |
| Vie scolaire (absences, retards) | fait : voir `docs/26-absences-retards.md` |

La pastille orange de « Notifications » compte les notifications non lues. Celle de « À valider » compte les propositions de l'IA en attente.

Un parent qui suit plusieurs enfants choisit l'enfant en haut du menu. Ce choix est gardé dans le navigateur (`localStorage`, clé `neorys.child`).

### Accueil (`/accueil`)

Tous les rôles arrivent sur `/accueil` après connexion. L'accueil affiche « Bonjour », la date du jour et des tuiles colorées :

- **Élève** : Dernières notes (avec « Retravailler avec mon tuteur » sous le seuil), Travail à faire, NEORYS · Ta prochaine étape, Vie scolaire, Messagerie, Notifications.
- **Parent** : d'abord l'accord de suivi si besoin, puis Dernières notes (la moyenne de la classe n'y apparaît que si l'établissement active le réglage `grades.class_average`, désactivé par défaut), NEORYS · Révision avec le tuteur (progression), Travail à faire, Vie scolaire, Notifications de l'enfant choisi.
- **Enseignant** : Mes classes, Contrôles (moyenne, élèves sous le seuil, révisions terminées), NEORYS · À valider, Travail à faire, Messagerie, Notifications.
- **Administration** : en plus, une tuile Mon établissement (élèves, enseignants, parents, classes).

### Relevé de notes (`/notes`)

L'entrée « Relevé de notes » du menu ouvre un tableau avec une ligne pour **chaque matière de la classe**, qu'elle soit suivie dans NEORYS ou non, et même sans note. Chaque ligne liste **toutes les évaluations notées par le professeur**, de la plus ancienne à la plus récente, avec la note, le titre et la date. Une évaluation que l'élève n'a pas (absence, devoir non rendu) apparaît avec « – non noté ».

Le relevé n'affiche ni la moyenne de l'élève, ni celle de la classe, ni de rang.

Ce que le relevé apporte par rapport à un relevé classique :

- Une matière suivie dans NEORYS (au moins un chapitre publié pour la classe) porte l'étiquette **NEORYS**.
- **Élève** : dans une matière NEORYS, une note sous le seuil est cliquable (pastille rouge 🧭). Elle ouvre le parcours de révision de ce contrôle (`/moi/notes/<id>`). Dans les autres matières, la note est en rouge mais pas cliquable, car il n'y a pas encore d'exercices.
- Le nom de la matière est cliquable : il ouvre ses chapitres et ses exercices pour une matière NEORYS (`/moi/dossiers/<cours>`), et sinon le dossier « Cours » de la matière (`/mes-cours/<cours>`, voir doc 24).
- **Parent** : le relevé est celui de l'enfant choisi dans le menu. Une note sous le seuil montre l'avancement de la révision (par exemple 🧭 3/6) et mène à la page de suivi de l'enfant. Rien n'est affiché avant l'accord de suivi.
- Une note retravaillée jusqu'au bout porte une coche verte.

Il s'agit d'un relevé de consultation. Le relevé officiel, édité par l'administration, arrive avec le lot VC6.

API :

| Méthode | Chemin | Qui |
|---|---|---|
| GET | `/api/grades/me/report` | élève |
| GET | `/api/parent/children/{id}/report` | parent (après l'accord de suivi) |

### Moyenne de la classe côté parent

La moyenne de la classe est **masquée par défaut** (réglage `grades.class_average` à faux). Le responsable de l'établissement peut l'afficher aux parents dans « Mon établissement », carte « Ce que voient les familles ». Elle apparaît alors dans la tuile « Dernières notes » et sur la page de suivi de l'enfant. Le relevé de notes n'affiche jamais de moyenne.

API : `PUT /api/administration/settings/grades.class_average` avec `{"value": true}` (permission `settings.manage`). Les autres réglages ne se changent pas par cette route.

## Installation

Il n'y a ni migration ni nouvelle variable d'environnement. Le relevé de notes ajoute deux routes au serveur : il faut donc reconstruire le serveur en même temps que l'interface.

Il s'installe après le lot VC1 (doc 22), car il utilise ses comptes parents et ses notifications.

### Avec Docker

```bash
git pull
docker compose up -d --build backend frontend
```

### Sans Docker

```bash
git pull
cd frontend
npm ci
npm run build        # produit frontend/dist, à servir par le serveur web
# puis redémarrer le serveur NEORYS (uvicorn) pour charger les routes du relevé
```

### Données de démonstration (facultatif)

```bash
cd backend
python -m app.cli seed-demo
python -m app.cli demo-moodle --tool-url http://localhost:5173
python -m app.cli demo-parents
python -m app.cli demo-matieres   # Français, Anglais, Histoire-géo, Physique-chimie, SVT : profs et notes
```

Le mot de passe de tous les comptes de démonstration est `demo`. Exemples : `ines` (élève), `martin` (enseignant), `admin` (administration), `samira.benali@exemple.ma` (parent).

## Tests

### Vérification automatique

```bash
cd frontend
npx tsc --noEmit     # types
npm run build        # construction
```

```bash
cd backend
python -m pytest -q tests/test_releve.py tests/test_parents.py
```

`test_releve.py` vérifie le regroupement par matière, la présence de toutes les matières de la classe (avec `demo-matieres`), l'évaluation sans note qui reste affichée, l'absence de moyenne et de rang, l'avancement vu par le parent, et le refus sans accord de suivi ou pour un autre rôle.

### Vérification à la main

1. Se connecter avec `ines` : l'accueil montre six tuiles, le menu a les rubriques « Vie de classe » et « NEORYS ».
2. Cliquer sur « Cahier de textes » : la page « bientôt » annonce le lot 3.
3. Se connecter avec `samira.benali@exemple.ma` : l'enfant suivi est en haut du menu.
4. Passer la langue en arabe : le menu passe à droite et les tuiles sont en miroir.
5. Avec `ines`, ouvrir « Relevé de notes » : cliquer sur le 7 rouge ouvre la révision NEORYS du contrôle, et cliquer sur « Mathématiques » ouvre les chapitres de la matière.
6. Avec `samira.benali@exemple.ma`, ouvrir « Relevé de notes » : le 7 montre l'avancement de la révision (🧭 3/6).
7. Réduire la fenêtre à la taille d'un téléphone : le menu se cache derrière ☰.

## Pour les développeurs

- Menu : `frontend/src/components/Layout.tsx` (fonction `useMenu`).
- Relevé de notes : `frontend/src/pages/Releve.tsx` et `backend/app/services/releve.py`.
- Accueil et pages « bientôt » : `frontend/src/pages/VieDeClasse.tsx`.
- Page d'arrivée après connexion : `homePath` dans `frontend/src/lib/auth.tsx` (renvoie `/accueil`).
- Textes : clés `vdc.*` dans `frontend/src/i18n/fr.ts`, `en.ts`, `ar.ts`.
