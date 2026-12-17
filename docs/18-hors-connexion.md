# Hors connexion sur téléphone (lot S5)

Décisions D26 (hors connexion d'abord) et D27 (moteur de domaine en deux versions). Ce lot couvre l'étage
« téléphone de l'élève » de la section 20.8 du document de conception ; le serveur d'établissement est le lot S7.

## Ce qui marche sans réseau

| Fonction | Sans réseau | Au retour du réseau |
|---|---|---|
| Ouvrir l'application | Oui (service worker, si HTTPS ou localhost) | — |
| Pages déjà lues ou téléchargées : accueil, dossiers, résumé du chapitre, progression, capsules | Oui (copie gardée par élève) | Mises à jour à la lecture suivante |
| Exercices du chapitre téléchargé | Oui | — |
| Vérification de la réponse finale | Provisoire (moteur léger) | Analyse complète ligne par ligne par le serveur, qui fait foi |
| Indices niveaux 1 à 4 | Oui : échelles préparées par le tuteur du serveur | Indices envoyés comme traces |
| Enregistrer la réponse | Mise en file d'envoi | Envoyée automatiquement, sans doublon |
| Question libre au tuteur, reformulation, solution, nouveaux chapitres | Non : message « cette action a besoin du réseau » | — |

## Paquet du chapitre — `GET /api/offline/bundle` (élève)

Pour chaque exercice jouable du chapitre :

- **kit du moteur léger** (`DomainEngine.light_kit`) : forme canonique de la réponse attendue (`eq:5/1`, `gt:-3/1`,
  `le:2/3`, `none`, `all`) et des réponses typiques de chaque erreur type (`answer_signature`), **sous forme
  d'empreintes salées** (SHA-256, 16 caractères). La réponse attendue n'est jamais envoyée en clair ; le corrigé
  rédigé non plus. Limite assumée : une empreinte d'une réponse simple peut être retrouvée par un élève qui s'acharne ;
  ce n'est pas un examen, et le serveur recorrige tout.
- **échelles d'indices** : calculées par `next_hint` du serveur, dans la langue du chapitre, pour « je bloque »,
  « erreur non reconnue » (le niveau 2, qui parlerait d'une réponse simulée, est remplacé par un conseil général)
  et chaque erreur type reconnue.
- **adresses à garder** (`prefetch`) : pages que le téléphone lit une fois pour les avoir sans réseau.

Taille mesurée sur le chapitre de démonstration (43 exercices) : 250 Ko, **16 Ko compressé** (budget : 2 Mo).
Application construite : 180 Ko compressé (budget : 1 Mo).

## Moteur léger — `frontend/src/offline/light.ts`

Lit une réponse résolue (`x > -3`, `-3 < x`, `x = 7/2`, `5`, chiffres arabes, virgule décimale, ≤ ≥), la ramène à
la même forme canonique que `solution_key` côté serveur (fractions exactes en BigInt), puis compare l'empreinte.
Il reconnaît aussi l'erreur type, la droite graduée (borne inversée) et la réponse entière d'un problème. Les lignes
intermédiaires restent « non vérifiées » hors connexion. SHA-256 est écrit en JavaScript pur : `crypto.subtle`
manque sur une adresse http. Le test `test_light_hash_matches_the_browser_engine` fige des valeurs calculées dans le
navigateur pour que les deux versions restent identiques.

## File d'envoi — `POST /api/offline/sync` (élève)

- Chaque trace (réponse, indice, résultat de capsule) reçoit **sur le téléphone** un identifiant et une date. Le
  serveur s'en sert comme clé : un renvoi après une coupure répond `duplicate` et ne crée rien.
- Ordre : indices d'abord (ils pondèrent la réussite de l'essai), puis réponses dans l'ordre où elles ont été faites,
  puis capsules ; un seul recalcul de l'élève à la fin.
- Les réponses prennent l'horloge du serveur (comme en ligne) ; l'heure du téléphone est gardée dans
  `client_meta.offline_at`, avec `source: "offline"` et la correction provisoire (`offline_verdict`).
- **Le serveur a le dernier mot.** Si son verdict diffère de celui du téléphone, l'écart est journalisé
  (`audit_log`, action `offline.divergence`) pour améliorer le moteur léger, et l'élève voit « corrigée autrement ».
- Envoi automatique : au retour du réseau, à l'ouverture, puis chaque minute tant que la file n'est pas vide.

## Appareil partagé

Tout ce que le téléphone garde est rangé dans IndexedDB sous l'identifiant de l'élève (`u:<id>:…`) : pages,
chapitre, file d'envoi. Rien n'est gardé pour un enseignant. À la déconnexion, les données restent rangées ; les
réponses en attente d'un élève partent à sa prochaine connexion, avec son propre compte. L'écran « Hors connexion »
permet d'effacer ses données du téléphone (les réponses non envoyées sont gardées, l'élève en est prévenu).
Changer d'élève demande le réseau une fois (connexion).

## Installer l'application sur un téléphone

Le navigateur n'accepte le service worker (application installable, ouverture sans réseau) qu'en **HTTPS** ou sur
`localhost`. Sur une adresse `http://IP:5173`, tout le reste fonctionne (chapitre téléchargé, correction
provisoire, file d'envoi) tant que la page reste ouverte, mais on ne peut pas rouvrir l'application sans réseau.
Pour le pilote : servir NEORYS en HTTPS (certificat de l'établissement ou Let's Encrypt derrière Caddy ou nginx),
puis « Ajouter à l'écran d'accueil » dans Chrome Android.

## Essai fait

Playwright, profil Pixel 7 : connexion d'Inès, « Télécharger mon chapitre », coupure du réseau, rechargement
(l'application s'ouvre), réponse fausse `x = 17/3` → « ne semble pas juste », indice 1/4 de l'échelle préparée,
réponse juste `x = 5`, enregistrement → « Réponse gardée sur le téléphone », bandeau « 2 traces en attente » ; retour
du réseau → envoi automatique, « 2 traces reçues », aucune erreur dans la console.

Non mesuré : un Android Go réel (mémoire, fluidité).
