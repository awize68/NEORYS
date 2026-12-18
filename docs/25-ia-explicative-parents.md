# 25. IA explicative pour les parents (« Comprendre »)

Ce lot aide les familles à comprendre la scolarité de leur enfant : ce que veut dire une note ou une compétence, ce que fait le tuteur NEORYS, et comment aider l'enfant à la maison. Les réponses arrivent dans la langue du parent (français, anglais ou arabe).

## Ce que voit le parent

Le menu NEORYS de l'espace parent a une entrée **Comprendre (IA)** (`/comprendre`). Le relevé de notes du parent a aussi un bouton « Comprendre ce relevé ».

- **Quatre questions toutes faites** :
  - « Où en est … ? » : nombre de notes, notes sous le seuil, avancement des révisions avec le tuteur.
  - « Que veut dire compétence ? » : les quatre états, le bilan de l'enfant, les compétences à consolider.
  - « Que fait le tuteur NEORYS ? »
  - « Comment aider … à la maison ? » : cinq conseils simples.
- **Expliquer une note** : le parent choisit une note dans la liste. La réponse dit si elle est sous le seuil et ce que le contrôle évaluait (matière NEORYS). Elle donne aussi l'avancement de la révision avec le tuteur.
- **Question libre** (500 caractères au plus) : la réponse vient de l'IA si elle est configurée, sinon du guide.

Chaque réponse indique sa source : « construite à partir des données de votre enfant » (guide) ou « réponse de l'IA ».

## Garde-fous

- **Seulement les données de l'enfant** : son prénom, ses notes et l'avancement de ses révisions et de ses compétences. Le nom de famille, les autres élèves et les moyennes ne sont jamais envoyés.
- **Questions sensibles** (santé, harcèlement, tristesse, sanction, injustice…, en français, anglais et arabe) : elles ne partent **jamais** à l'IA. Le parent est invité à contacter l'établissement, et en cas d'urgence les services d'urgence.
- **Consignes de l'IA** (prompt `explain_for_parent`, `backend/app/llm/prompts.py`) :
  - aucun avis sur un professeur ni sur une note ;
  - aucune comparaison avec d'autres élèves ;
  - aucun diagnostic ;
  - aucune invention, 150 mots au plus ;
  - renvoi vers l'établissement pour le sensible.
- **Questions toutes faites** : la réponse est toujours celle du guide, exacte et vérifiable. L'IA ne sert qu'aux questions libres.
- **Profil légal du pays** : si `foreign_ai_api` est faux, une IA distante n'est pas appelée. Le guide répond seul.
- **Rien n'est conservé** de la conversation. L'appel à l'IA est journalisé comme les autres appels (`llm_call` : empreinte de l'entrée et réponse).
- **Limite** : 30 questions libres par heure et par parent.
- **Accès** : uniquement le parent d'un enfant dont l'accord de suivi est donné. Sinon le serveur répond 403.

## Installation

Pas de migration ni de nouvelle variable d'environnement.

```bash
git pull
docker compose up -d --build backend frontend
```

Sans Docker : redémarrer le serveur NEORYS, puis `cd frontend && npm ci && npm run build`.

### Choisir l'IA

L'IA utilisée est celle de NEORYS (`NEORYS_LLM_PROVIDER` dans `backend/.env`) :

- `offline` (défaut) : **pas d'IA**. Toutes les réponses viennent du guide, y compris pour les questions libres : le guide choisit le sujet le plus proche ou propose les questions toutes faites. C'est suffisant pour une démonstration.
- `ollama` : modèle local, recommandé pour un hébergement dans l'établissement.
- `anthropic` ou `openai_compat` : IA distante, refusée si le profil légal du pays l'interdit.

## Tests

```bash
cd backend
python -m pytest -q tests/test_parent_explain.py
cd ../frontend
npx tsc --noEmit && npm run build
```

`test_parent_explain.py` vérifie les points suivants :

- les réponses des questions toutes faites viennent des données de l'enfant ;
- la langue suit celle du parent (français, anglais, arabe) ;
- une question sensible ne part pas à l'IA ;
- une question libre part à l'IA avec seulement le prénom et les faits de l'enfant (IA simulée) ;
- l'accès est refusé sans accord de suivi, à un autre parent et à un professeur.

### Vérification à la main (données de démonstration)

1. Se connecter avec `samira.benali@exemple.ma` et ouvrir « Comprendre (IA) ».
2. Cliquer sur « Où en est Inès ? » : la réponse donne les notes sous le seuil et la révision 3 étapes sur 6.
3. Choisir la note de mathématiques (7/20), puis cliquer sur « Expliquer » : la réponse donne les compétences du contrôle et la révision.
4. Écrire « Mon fils est triste et ne veut plus aller en classe » : la réponse invite à contacter l'établissement.
5. Passer en arabe : les réponses arrivent en arabe.

## API

| Méthode | Chemin | Corps |
|---|---|---|
| GET | `/api/parent/children/{id}/explain` | – (questions et notes que l'on peut expliquer) |
| POST | `/api/parent/children/{id}/explain` | `{"topic": "overview" \| "grade" \| "competencies" \| "tutor" \| "home" \| "question", "grade_id"?, "question"?}` |

Réponse : `{"answer", "contact_teacher", "source": "guide" | "ai"}`.

## Fichiers

- Serveur :
  - `backend/app/services/parent_explain.py` : guide, garde-fous, appel à l'IA
  - `backend/app/api/family.py` : les routes `explain`
  - le prompt dans `backend/app/llm/prompts.py`
  - les textes `explain.*` dans `backend/app/i18n/catalog.py`
- Interface :
  - `frontend/src/pages/Comprendre.tsx`
  - les textes `explain.*` dans `frontend/src/i18n/`
