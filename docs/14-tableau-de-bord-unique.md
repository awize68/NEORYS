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

## Progressions par niveau et matière, sous-dossiers gérés par l'enseignant
Un enseignant intervient souvent sur plusieurs niveaux (de la 6e à la terminale) et plusieurs matières, avec plusieurs
classes par niveau. Ses dossiers vivent donc au niveau **niveau × matière**, pas classe par classe :
- **Progression** (`teaching_plan`) : un enseignant principal × un niveau × une matière, quelle que soit l'année de la
  classe (une classe créée après l'ouverture d'une nouvelle année rejoint la même progression ; migration 0018). Toutes ses classes
  de ce niveau dans cette matière la partagent : mêmes sous-dossiers, mêmes chapitres, même ordre (`plan_chapter`).
- **Publication par classe** (`course_pack.status`) : chaque chapitre se publie pour toutes les classes de la
  progression ou classe par classe (`PATCH .../chapters/{pack} {status, classes?}`).
- Le responsable crée seulement les racines : niveaux, matières de chaque niveau, classes, et l'enseignant de chaque
  classe × matière. L'enseignant complète : sous-dossiers (un niveau, ex. « Physique » et « Chimie », « Analyse » et
  « Géométrie ») et chapitres.
- Navigation de l'enseignant : Mes classes → niveau → matière (la progression, avec ses classes) → sous-dossiers →
  chapitres. L'élève : Ma classe → matière → sous-dossiers → chapitres publiés pour sa classe (sans sous-dossier vide).
- Une classe rejoint seule la bonne progression si le responsable change son niveau ou son enseignant ; les chapitres
  qu'elle n'avait pas y arrivent en brouillon. Rien n'est supprimé.
- Un sous-dossier qui contient des chapitres n'est jamais supprimé (réponse 409, `ON DELETE RESTRICT`) : l'enseignant
  déplace d'abord ses chapitres.
- Un co-enseignant d'une classe travaille dans la progression de l'enseignant principal de cette classe.
- API : `GET /api/courses/{code}/chapters` (progression, classes, état par classe), `POST .../chapters {pack, section?}`,
  `POST .../sections {title}`, `PATCH .../sections/{id} {title?, move?}`, `DELETE .../sections/{id}`,
  `PATCH .../chapters/{pack} {status?, classes?, section?, move?}`.
- **Documents partagés, sans copie** (`resource_course`) : un document est déposé une fois ; « Pour quelles classes ? »
  propose toutes les classes de la progression, cochées par défaut. Il sert ensuite les classes choisies : liste des
  documents, éléments « À valider », sources du tuteur. `PUT .../resources/{id}/classes` change le choix. Le même
  fichier déposé depuis une autre classe n'est pas dupliqué. Une classe qui rejoint la progression reçoit ses documents.
- **Publication** : « Publier… » demande « Pour quelles classes ? » (toutes cochées) ; une pastille par classe publie
  ou retire pour cette classe seule. Les sous-dossiers servent toutes les classes ; une classe ne voit un sous-dossier
  que s'il contient un chapitre publié pour elle.
- Migrations 0015 (sous-dossiers), 0017 (documents partagés, reprise : chaque document existant sert toutes les classes
  de sa progression) et 0016 (progressions, reprise des données : sous-dossiers de même nom fusionnés,
  retour arrière testé).
