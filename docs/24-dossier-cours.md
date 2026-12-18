# 24. Dossier « Cours » de l'élève

Le menu « Vie de classe » de l'élève a une entrée **Cours**. Le cahier de textes, lui, reste réservé au travail à faire (lot VC3).

## Ce que voit l'élève

- **Cours** (`/mes-cours`) : un dossier par matière de l'élève, avec le nombre de cours et le nom des professeurs.
- **Une matière** (`/mes-cours/<cours>`) : un sous-dossier par professeur, avec les cours qu'il a rendus visibles. Le professeur principal vient en premier, puis les co-enseignants.
- Chaque cours a deux boutons :
  - **Ouvrir** : affiche ou télécharge le document (PDF, Word, PowerPoint, texte).
  - **S'exercer avec le tuteur** : ouvre le chapitre NEORYS du document, directement sur l'onglet des exercices (`?onglet=exercer`). Si le document n'est rattaché à aucun chapitre publié, le bouton ouvre le dossier de la matière.
- En bas de page, « Voir les chapitres » ouvre tous les chapitres de la matière.

Seule la dernière version visible d'un document est montrée.

## Ce que fait le professeur

Rien de nouveau à apprendre : le professeur dépose ses documents comme avant, dans « Préparer un chapitre ». Chaque document a maintenant une case **Visible par les élèves**.

La case est **décochée par défaut**. Un document déposé pour le tuteur (sujet de contrôle, corrigé) n'est donc jamais montré par erreur. La case vaut pour toutes les versions du document, et une nouvelle version garde le choix de la précédente.

Le document reste partagé avec les classes choisies au dépôt (« Pour quelles classes ? ») : les élèves de ces classes le voient tous.

## Sécurité

- Un élève ne voit que les matières de ses classes.
- Il ne peut ouvrir que des documents cochés « visible » et partagés avec l'une de ses classes. Pour tout autre document, le serveur répond 404, même si l'identifiant est connu.
- Les parents et les professeurs n'utilisent pas ces routes : elles leur répondent 403.

## Installation

Ce lot ajoute une **migration** : la colonne `resource.student_visible`, à `false` pour tous les documents existants. Il n'y a pas de nouvelle variable d'environnement.

### Avec Docker

```bash
git pull
docker compose up -d --build backend frontend
docker compose exec backend alembic upgrade head
```

### Sans Docker

```bash
git pull
cd backend
alembic upgrade head          # migration 0023
# redémarrer le serveur NEORYS (uvicorn)
cd ../frontend
npm ci
npm run build
```

Pour revenir en arrière : `alembic downgrade 0022` supprime la colonne. Tous les documents redeviennent alors invisibles pour les élèves.

## Tests

### Vérification automatique

```bash
cd backend
python -m pytest -q tests/test_course_library.py
cd ../frontend
npx tsc --noEmit && npm run build
```

`test_course_library.py` vérifie les points suivants :
- un document est caché tant que le prof ne l'a pas coché ;
- le sous-dossier porte le nom du prof ;
- le fichier s'ouvre une fois le document coché ;
- un sujet de contrôle non coché reste inaccessible ;
- un élève d'une autre classe n'y a pas accès ;
- un professeur reçoit 403 sur ces routes.

### Vérification à la main (données de démonstration)

1. Se connecter avec `martin` et ouvrir « Préparer un chapitre ». Cocher « Visible par les élèves » sur « Cours — Équations… » et laisser « Contrôle n°1 » décoché.
2. Se connecter avec `ines` et ouvrir « Cours ». Le dossier Mathématiques indique 1 cours.
3. Ouvrir Mathématiques : le sous-dossier « Mme Martin (fictif) » contient le cours. « Ouvrir » télécharge le fichier Word.
4. Cliquer sur « S'exercer avec le tuteur » : le chapitre s'ouvre sur l'onglet « M'exercer avec mon tuteur ».
5. Se connecter avec `lea` (6e A) : le cours de 3e A n'apparaît pas.

## API

| Méthode | Chemin | Qui |
|---|---|---|
| GET | `/api/me/library` | élève : ses matières |
| GET | `/api/me/library/{cours}` | élève : sous-dossiers par prof et documents |
| GET | `/api/me/library/files/{document}` | élève : le fichier |
| PUT | `/api/courses/{cours}/resources/{document}/students` `{"visible": true}` | prof ou administration |

## Fichiers

- Serveur :
  - `backend/app/services/course_library.py`
  - `backend/app/api/library.py`
  - la case dans `backend/app/api/resources.py`
  - la migration `backend/alembic/versions/20261218_0023_course_library.py`
- Interface :
  - `frontend/src/pages/CourseLibrary.tsx`
  - la case dans `frontend/src/pages/Resources.tsx`
  - l'onglet d'arrivée dans `frontend/src/pages/Home.tsx` (`StudentChapter`)
