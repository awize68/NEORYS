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

## Reste à faire (seconde partie)

- Sujets et corrigés dans le téléchargement hors connexion (bundle S5) et dans les paquets de contenu.
- Figures des sujets (JSXGraph) et pages du PDF affichées à côté des questions.
- Tableau de bord enseignant : résultats des examens blancs de ses classes.
- Packs pays d'autres pays (BEM et Bac en Algérie…), quand un premier client les demande.
