# 20 — Préparer le Brevet / le Bac (lot S10, première partie)

Une bibliothèque d'annales **par pays**, commune à tous les élèves d'un niveau d'examen, quels que soient leur
classe ou leur professeur. Elle ne dépend pas des dossiers des enseignants.

## Où la déclarer : le pack pays (`data/country-packs/<code>/exams.yaml`)

- `exams` : examens nationaux, leur niveau et leurs épreuves (durée, points). France : Brevet (3e), épreuves
  anticipées du Bac (1re), Bac (Tle).
- `sources` : sources officielles des sujets (ministère, organisme d'examens), leurs domaines, leur licence et
  `reuse` (`allowed`, `to_confirm`, `forbidden`). Aucun site d'annales commercial : pas de collecte libre sur le Web.
  Un lien n'est accepté que s'il est en HTTPS sur un domaine déclaré, redirections comprises.

## Chaîne de préparation

1. **Import** (le Responsable de l'établissement, menu Outils → Annales d'examens) : fichier PDF/DOCX ou lien officiel.
   Le texte est lu sans IA, en blocs. Un même fichier ne peut pas entrer deux fois.
2. **Préparation par l'IA** : prompt versionné `exam_prepare` ; le fournisseur se règle à part avec
   `NEORYS_EXAM_LLM_PROVIDER` et `NEORYS_EXAM_LLM_MODEL` (vide : celui de `LLM_PROVIDER`), il reste
   interchangeable (Claude, compatible OpenAI, modèle local). Si le profil légal du pays met
   `foreign_ai_api: false`, une IA distante est refusée. Un sujet en arabe est préparé en arabe.
3. **Relecture** : chaque question (énoncé, type de réponse, réponse attendue, méthode, indices, corrigé, erreurs
   fréquentes, barème, astuces) est corrigée si besoin puis validée. Toute modification remet la question à relire.
4. **Licence** : case « licence vérifiée » obligatoire pour publier (cochée d'office pour une source `allowed`).
5. **Publication** : le sujet apparaît chez tous les élèves du niveau. Les questions sont indexées
   (plongements) dans le RAG local pour retrouver la même méthode dans d'autres annales.

## Côté élève

- L'entrée « Préparer le Brevet » (ou « le Bac ») n'apparaît dans le menu principal qu'aux niveaux d'examen.
- **Entraînement** : réponse vérifiée par SymPy (jamais par le LLM) quand elle est un nombre ou une expression,
  retour ciblé sur les erreurs fréquentes, aide progressive : méthode → indices → corrigé, puis questions
  semblables d'autres annales.
- **Examen blanc** : durée officielle, compte à rebours, aucune aide ni correction avant de rendre la copie
  (rendue d'office à la fin du temps). Ensuite : note automatique des réponses chiffrées, corrigé et barème,
  auto-évaluation des questions rédigées, note ramenée au barème du pays (/20).

## Démo

`python -m app.cli demo-annales` (sans rien effacer) : attribue le pack France au pays de l'établissement de
démonstration s'il n'en a pas, crée la classe 3e B et l'élève `noah`, importe deux sujets d'entraînement
**fictifs** rédigés par NEORYS (`data/exams/fr/`). Le sujet A est publié ; le sujet B attend la relecture.
Leur accompagnement est rejoué depuis `data/llm_recordings/` (aucun appel réseau).

## Seconde partie

- **Hors connexion** : « Garder sur ce téléphone » (page des annales) télécharge les sujets publiés du niveau
  (`GET /api/exams/offline`). Sans réseau, l'élève s'entraîne ou passe un examen blanc sur le téléphone. Une
  réponse numérique est vérifiée tout de suite par empreinte salée (même principe que le moteur léger S5) ; une
  expression ou une rédaction est vérifiée au retour du réseau. Le travail garde l'identifiant créé sur le
  téléphone : `POST /api/exams/offline/sync` le crée puis le complète, sans doublon, et revérifie chaque
  réponse. La note affichée hors connexion est provisoire. Le corrigé est dans le téléchargement (il doit
  s'afficher sans réseau) : l'examen blanc hors connexion repose donc sur la confiance, comme un sujet papier.
- **Figures** : le Responsable peut joindre à une question une figure (même format que la fenêtre « Figure »,
  objets donnés ; une construction de référence s'affiche pas à pas dans le corrigé). Elle est vérifiée avant
  enregistrement et s'affiche avec l'énoncé de l'exercice, en ligne comme hors connexion. Le sujet original (PDF)
  s'ouvre depuis la bibliothèque.
- **Tableau de bord du prof** : carte « Examens blancs » aux niveaux d'examen
  (`GET /api/exams/classes/{cours}/results`) : dernière note de chaque élève, moyenne par sujet ramenée au barème
  du pays, et les trois questions les moins réussies, avec leurs compétences, à reprendre en classe.

## Reste à faire

- Figures proposées par l'IA à la préparation (aujourd'hui saisies par le Responsable).
- Packs pays d'autres pays (BEM et Bac en Algérie…), quand un premier client les demande.
- Sujets dans les paquets de contenu du serveur d'établissement (S7).
