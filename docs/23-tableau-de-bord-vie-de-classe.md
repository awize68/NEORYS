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
| Vie scolaire (absences, retards), Emploi du temps | VC5 |

La pastille orange de « Notifications » compte les notifications non lues. Celle de « À valider » compte les propositions de l'IA en attente.

Un parent qui suit plusieurs enfants choisit l'enfant en haut du menu. Ce choix est gardé dans le navigateur (`localStorage`, clé `neorys.child`).

### Accueil (`/accueil`)

Tous les rôles arrivent sur `/accueil` après connexion. L'accueil affiche « Bonjour », la date du jour et des tuiles colorées :

- **Élève** : Dernières notes (avec « Retravailler avec mon tuteur » sous le seuil), Travail à faire, NEORYS · Ta prochaine étape, Vie scolaire, Messagerie, Notifications.
- **Parent** : d'abord l'accord de suivi si besoin, puis Dernières notes avec la moyenne de la classe (si le réglage `grades.class_average` est actif), NEORYS · Révision avec le tuteur (progression), Travail à faire, Vie scolaire, Notifications de l'enfant choisi.
- **Enseignant** : Mes classes, Contrôles (moyenne, élèves sous le seuil, révisions terminées), NEORYS · À valider, Travail à faire, Messagerie, Notifications.
- **Administration** : en plus, une tuile Mon établissement (élèves, enseignants, parents, classes).

La page `/notes` liste toutes les notes de l'élève.

## Installation

Ce lot ne touche que l'interface. Il n'y a ni migration ni nouvelle variable d'environnement.

Il s'installe après le lot VC1 (doc 22), car il utilise ses comptes parents et ses notifications.

### Avec Docker

```bash
git pull
docker compose up -d --build frontend
```

### Sans Docker

```bash
git pull
cd frontend
npm ci
npm run build        # produit frontend/dist, à servir par le serveur web
```

### Données de démonstration (facultatif)

```bash
cd backend
python -m app.cli seed-demo
python -m app.cli demo-moodle --tool-url http://localhost:5173
python -m app.cli demo-parents
```

Le mot de passe de tous les comptes de démonstration est `demo`. Exemples : `ines` (élève), `martin` (enseignant), `admin` (administration), `samira.benali@exemple.ma` (parent).

## Tests

### Vérification automatique

```bash
cd frontend
npx tsc --noEmit     # types
npm run build        # construction
```

Le serveur n'a pas changé : la suite `pytest` du lot VC1 reste valable.

### Vérification à la main

1. Se connecter avec `ines` : l'accueil montre six tuiles, le menu a les rubriques « Vie de classe » et « NEORYS ».
2. Cliquer sur « Cahier de textes » : la page « bientôt » annonce le lot 3.
3. Se connecter avec `samira.benali@exemple.ma` : l'enfant suivi est en haut du menu, la tuile des notes montre la moyenne de la classe.
4. Passer la langue en arabe : le menu passe à droite et les tuiles sont en miroir.
5. Réduire la fenêtre à la taille d'un téléphone : le menu se cache derrière ☰.

## Pour les développeurs

- Menu : `frontend/src/components/Layout.tsx` (fonction `useMenu`).
- Accueil, page des notes et pages « bientôt » : `frontend/src/pages/VieDeClasse.tsx`.
- Page d'arrivée après connexion : `homePath` dans `frontend/src/lib/auth.tsx` (renvoie `/accueil`).
- Textes : clés `vdc.*` dans `frontend/src/i18n/fr.ts`, `en.ts`, `ar.ts`.
