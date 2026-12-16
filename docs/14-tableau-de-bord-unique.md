# 14 — Tableau de bord unique (lot S2)

Une seule organisation pour tous : **Classe → Matière → Chapitres** (API `GET /api/home`).

**Enseignant** — page d'accueil **Mes classes** (`/mes-classes`) : une carte par enseignement (classe ×
matière), visible aussi par les co-enseignants. En ouvrant une carte (`/mes-classes/<cours>`), l'enseignant voit
ses chapitres dans l'ordre de sa progression, avec leur état (`course_pack.status`) :
brouillon → à valider → publié (et « Retirer » pour revenir en brouillon). Il peut réordonner (↑ ↓) et ajouter un
chapitre de la bibliothèque de sa matière (en brouillon). « Déposer un document » mène au module d'analyse des
ressources existant.

**Élève** — accueil (`/moi`) : « Ta prochaine étape » (recommandeur) et une tuile par matière avec les seuls
chapitres **publiés**. Un chapitre (`/moi/cours/<cours>/chapitres/<pack>`) a trois onglets : **Cours** (résumé),
**M'exercer avec mon tuteur** (exercices, indices, question libre au tuteur, qui a besoin d'un exercice en cours)
et **Ma progression**. « Mon parcours » (`/moi/parcours`) garde la vue de tous les chapitres.

Règles :
- les chapitres déjà rattachés avant la migration 0012 sont publiés ; ceux qu'ajoute un responsable ou un
  enseignant naissent en brouillon ; ceux que crée la connexion ENT restent publiés (D20) ;
- l'élève ne voit pas un chapitre non publié (accueil, parcours, résumé) ; l'enseignant voit tout ;
- le chapitre de travail d'un cours (exercices, tuteur) est le dernier chapitre publié de la progression.

Limite connue : créer un chapitre entièrement nouveau à partir d'un document demande de produire un nouveau pack
(contenus, plus tard) ; aujourd'hui le dépôt enrichit les chapitres existants.

## Niveaux et dossiers (retour de Hafid sur S2)

- **Le responsable** définit les **niveaux** de l'année et, pour chacun, ses **matières** (réglage
  `levels.catalog`, écran « Mon établissement »). Il affecte chaque **classe (cohorte)** à un niveau : la classe
  reçoit alors un **dossier par matière** du niveau (un dossier = un enseignement classe × matière). Ajouter une
  matière à un niveau crée le dossier dans toutes ses classes ; un dossier n'est jamais supprimé automatiquement.
  Il confie chaque dossier à un enseignant.
- **L'enseignant** voit d'abord ses **niveaux**, puis dans chaque niveau le **dossier de sa matière** avec ses
  classes ; il gère seul les chapitres de son dossier (brouillon, à valider, publié, ordre).
- **L'élève** : menu **Ma classe** avec un dossier par matière ; en ouvrant un dossier, les chapitres publiés.
