# Espace élève : progression par chapitre et résumé de cours

## « Mon parcours » (`/moi`)

Pour chaque chapitre (pack) de chaque cours de l'élève, l'écran montre :

- une phrase de synthèse (« Tu as 5 compétences acquises sur 6 et 1 en bonne voie… ») et la répartition des états ;
- chaque compétence formulée pour l'élève (`student_label` dans `competencies.yaml`, « Je sais… »), sans code ni poids de preuves ;
- son état avec des libellés pour l'élève : *Pas encore vue*, *À consolider*, *En bonne voie*, *Acquise* (états du moteur : `not_observed`, `fragile`, `in_progress`, `mastered`) ;
- son évolution séance par séance (historique `competency_mastery_history`), une flèche de tendance et un message encourageant.

Le détail des traces (l'ancien écran) reste accessible par « Le détail de mes exercices » (`/moi/exercices`).

API : `GET /api/students/{id|me}/progress`. La structure est une liste de chapitres : un cours avec plusieurs packs (`course_pack`) ou plusieurs cours donnent plusieurs chapitres. Un enseignant y a accès pour les élèves de ses cours.

## Résumé de cours (`/moi/chapitres/{pack}`)

Contenu rédigé dans le pack, fichier `summary.yaml` (objet `Method`, table `method`, migration 0003) :

- `essentials` : l'essentiel du chapitre, en points à retenir ;
- `methods` : fiches méthodes avec les étapes, des astuces reliées aux erreurs types qu'elles aident à éviter, et des exemples résolus commentés ligne à ligne.

Règles :

1. **Exemples vérifiés.** Chaque exemple est contrôlé par le moteur de domaine comme une activité (solution, équivalence de chaque ligne avec la précédente, droite graduée, réponse de contexte annoncée dans la conclusion) au chargement du pack (`validate-pack` échoue sinon) et à nouveau avant chaque affichage : un exemple qui échoue n'est pas montré. La vérification affichée sous l'exemple (substitution de la solution, valeur test pour une inéquation) est calculée par SymPy (`solution_check` du moteur).
2. **Contenu publiable seulement.** Jamais un objet `rejected` ou `to_review` ; un objet de provenance IA seulement s'il est `validated`. Le contenu saisi dans le pack est publiable au statut `proposed`, comme le reste du pack. La fiche actuelle est un brouillon rédigé par Claude, au statut `proposed` : à relire par un enseignant.
3. **Astuces personnalisées.** Une astuce est mise en avant (« Pour toi ») quand l'élève a une hypothèse de difficulté encore active sur l'une de ses erreurs types (ouverte, confirmée, en résolution, signalée), et marquée « piège déjà surmonté » quand la difficulté est résolue. Une méthode est marquée « Pour toi » si elle porte une telle astuce ou une compétence à consolider ou en bonne voie.

API : `GET /api/students/{id|me}/chapters/{pack}/summary?course=…&session=…`.

## Mise à jour d'une installation existante

Après `git pull`, appliquer la migration et recharger le pack :

```bash
cd backend
.venv/bin/alembic upgrade head
.venv/bin/python -m app.cli load-pack
```
