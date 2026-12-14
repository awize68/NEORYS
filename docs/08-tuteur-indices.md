# Tuteur : indices progressifs (« M'exercer »)

L'élève résout un exercice ligne par ligne. SymPy vérifie chaque ligne dès qu'elle est écrite. En cas d'erreur, ou s'il le demande, le tuteur propose des **indices de plus en plus précis, sans jamais donner la solution de l'exercice**. Inspiré du mode « tutorat » de Dinobot, mais avec la logique NEORYS : l'indice est choisi par des règles à partir du diagnostic du moteur, le contenu vient du pack validé par l'enseignant, et le LLM ne fait que reformuler, à la demande.

## L'échelle d'indices

| Niveau | Contenu | Source |
| --- | --- | --- |
| 1. Relance | Une question générale qui invite à se relire | `nudge` (ou `nudge_error`) dans `hints.yaml` |
| 2. Où et pourquoi | Erreur : la ligne qui change les solutions et un contre-exemple calculé (« avec x = 25/3, ta ligne 2 est vraie mais ta ligne 1 est fausse »). Blocage : la prochaine opération utile (développer, regrouper les x, enlever la constante, diviser par le coefficient). | Calculé par le moteur (`counter_check`, `next_move`) |
| 3. La règle | La règle de cours concernée, avec un lien vers la fiche méthode | `rule` et `method` dans `hints.yaml` |
| 4. Un exemple semblable | Un exercice voisin entièrement résolu et commenté | `example` dans `hints.yaml`, revérifié par SymPy |

**Choix de l'échelle (déterministe).** Erreur type reconnue par le moteur (M01 à M08) : l'échelle de cette erreur type. Erreur non reconnue ou élève bloqué (lignes justes mais x pas encore isolé) : l'échelle de la compétence principale de l'activité (C1 à C6). Le niveau monte à chaque demande pour la même échelle, au sein d'un même essai ; au-delà du dernier niveau, le tuteur invite l'élève à essayer seul et rappelle que son professeur voit sa demande d'aide.

**Garanties.**
- Le contre-exemple du niveau 2 est choisi parmi les solutions de la ligne FAUSSE : ce n'est jamais une solution de l'exercice (testé pour tous les exercices et toutes les transformations fautives du catalogue).
- Un exemple semblable ne reprend jamais l'énoncé d'une activité ou d'une question d'évaluation du pack : `validate-pack` échoue sinon.
- La vérification ligne par ligne montrée à l'élève (`POST /api/tutor/check`) ne contient ni la solution attendue ni le nom de l'erreur type. L'analyse complète (`/api/analysis/preview`) est désormais réservée à l'enseignant, et la liste des activités n'envoie plus le corrigé à l'élève.
- Une échelle `rejected` ou `to_review` n'est jamais utilisée. Les échelles du pack sont un brouillon rédigé par Claude, au statut `proposed` : à relire par un enseignant.

## Contre le décrochage : progrès visibles et porte de sortie

Un tuteur « socratique pur », qui ne donne jamais la réponse, peut décourager des adolescents au point qu'ils abandonnent. NEORYS garde l'échelle d'indices, mais ajoute :

- **Des marques de progrès concrètes** : la vérification affiche « 2 lignes justes sur 3 » et un message encourageant qui dit ce qui va bien avant ce qui coince (« Tes 2 premières lignes sont justes : bon début. La ligne 3 change les solutions… »). Après l'envoi, le message distingue une réussite sans indice, avec indices, ou après la solution.
- **Une porte de sortie** : l'élève peut afficher la solution rédigée de l'exercice quand il a vu tous les indices de la difficulté en cours, après 3 essais faux d'affilée sur la même ligne, ou après 6 minutes sans nouvelle ligne juste (`mastery_policy.yaml`, `hints.solution`, réglable par le professeur). Il confirme d'abord, avec un message qui dédramatise et qui annonce les conséquences.
- **La solution vient du corrigé validé** (`worked_solution` de l'activité), revérifié par SymPy avec le contrôle par substitution. Rien n'est inventé par l'IA. Un exercice sans corrigé ligne à ligne n'offre pas cette porte.
- **Un exercice jumeau** est proposé juste après, à refaire seul : même type, même compétence principale, même erreur type visée si possible, difficulté la plus proche, jamais le même énoncé, un exercice d'entraînement de préférence (une activité de vérification seulement en dernier recours, jamais une question d'évaluation).
- **La solution affichée est une trace** (`hint_request` de niveau 5) : l'essai ne compte pas comme une réussite (aucune preuve positive, facteur 0) et n'écarte aucune hypothèse de difficulté. Le professeur la voit dans la fiche élève, avec la raison et l'exercice jumeau proposé.

`POST /api/tutor/solution` (élève) renvoie la solution et l'exercice jumeau ; `POST /api/tutor/check` et `POST /api/tutor/hints` indiquent si la solution est accessible (`solution.available`, `solution.reason`). Les signes de blocage (essais sur la même ligne, temps sans progrès) sont mesurés par l'interface ; le serveur applique la règle du pack. Migration `0005`.

## Traces et maîtrise

Chaque indice demandé (niveaux 1 à 4) est une trace immuable (`hint_request`), rattachée à l'essai par un identifiant `attempt_id`, repris dans la réponse enregistrée (`learning_event.client_meta`). Au recalcul du profil, l'indice le plus précis reçu pendant l'essai pondère la réussite (`mastery_policy.yaml`, section `hints`, politique v2) :

- preuves positives multipliées par 0,75 (niveau 1), 0,5 (niveaux 2 et 3), 0,25 (niveau 4) ; les preuves négatives ne changent pas ;
- à partir du niveau 2, la réussite n'est plus une preuve forte : elle ne compte pas comme réussite discriminante ou de vérification pour la maîtrise, n'écarte pas une hypothèse de difficulté et ne valide pas une remédiation. Une simple relance laisse la réussite forte.

Le niveau d'indice est enregistré sur chaque preuve (`evidence.hint_level`).

## Côté enseignant

- **Fiche élève** : une carte « Indices demandés au tuteur » (répartition par niveau, par erreur type ou compétence, indices demandés sur des exercices non enregistrés), et pour chaque trace la liste des indices reçus ; les preuves obtenues avec aide sont marquées « (aidé) ».
- **Analyser une réponse** : « Premier indice » puis « Indice suivant » montrent l'échelle que verrait l'élève, sans rien enregistrer.

## Reformulation par le LLM (optionnelle)

Sous un indice de niveau 1 à 3, l'élève peut cliquer « Je ne comprends pas : reformuler ». Le LLM configuré (Ollama qwen3.5:9b par exemple) reçoit le texte de l'indice, jamais la solution, avec la consigne de n'ajouter aucun nombre ni calcul. Garde-fou : une reformulation qui contient un nombre absent de l'indice d'origine est refusée et l'élève garde le texte du pack. Hors ligne, le texte du pack est conservé. Chaque appel est journalisé (`llm_call`).

## API

- `POST /api/tutor/check` : vérification ligne par ligne (élève et enseignant).
- `POST /api/tutor/hints` : l'élève demande un indice (enregistré). Corps : `activity`, `steps`, `number_line`, `context_answer`, `attempt_id`.
- `POST /api/tutor/hints/{id}/rephrase` : reformulation par le LLM.
- `POST /api/tutor/hints/preview` : aperçu enseignant, avec `previous` (niveau déjà atteint par échelle).
- `POST /api/students/me/attempts` accepte `attempt_id`.

Migration : `0004` (tables `hint_ladder`, `hint_request`, colonne `evidence.hint_level`).

## Limite connue

Une erreur type repérée pendant la rédaction puis corrigée grâce aux indices n'ouvre pas d'hypothèse de difficulté : elle reste visible dans la liste des indices de la fiche élève, et la réussite est pondérée. En faire une preuve de diagnostic est une évolution possible.
