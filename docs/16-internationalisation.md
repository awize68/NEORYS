# 16 — Internationalisation (lot S3, première partie)

Référence : document de référence v1.3, section 20 (lot S3).

## Langue de l'interface
- Dictionnaires dans `frontend/src/i18n/` : `fr.ts` (langue source), `en.ts` (toutes les clés, vérifié par TypeScript à la compilation), `ar.ts` (écran test RTL, partiel : une clé absente retombe sur l'anglais).
- `t("cle", { n: 3 })` remplace `{n}` ; avec `count`, les formes plurielles `cle_one`, `cle_other` (et `_zero`, `_two`, `_few`, `_many` selon la langue) sont choisies par `Intl.PluralRules`. Nombres, pourcentages et dates passent par `Intl` (`fmtNumber`, `fmtPercent`, `fmtDate`).
- Langue retenue : celle du compte (`app_user.locale`, migration 0014), sinon le réglage `locale.ui` de l'établissement (en cascade), sinon le français. Avant connexion : le dernier choix du navigateur, ou sa langue.
- Langues proposées : réglage `locales.available` (défaut `fr`, `en`), limité aux langues qui ont un dictionnaire. L'établissement de démonstration propose aussi l'arabe.
- API : `GET /api/auth/me` renvoie `locale` et `locales` ; `PATCH /api/auth/me {locale}` enregistre le choix (`null` revient à la langue de l'établissement).
- Sélecteur de langue sur la page de connexion et dans l'en-tête.

## Sens d'écriture (RTL)
- `dir="rtl"` et `lang` sont posés sur `<html>`. Les styles utilisent des propriétés logiques (`ms-`, `pe-`, `start-`, `text-start`, `border-s`...) qui se retournent seules.
- Les expressions mathématiques (police à chasse fixe, saisie des calculs) restent écrites de gauche à droite.

## Nombres selon la langue (moteur)
`backend/app/i18n/numbers.py`, appliqué avant toute analyse d'une saisie d'élève :
- chiffres de toute écriture (arabe oriental, persan, devanagari...) ramenés à 0-9 ;
- séparateur décimal arabe `٫`, séparateur de milliers `٬` et espaces insécables ;
- langues à virgule décimale (fr, es, pt...) : `2,5` = 2.5, `1 500` = 1500 ;
- langues à point décimal (en, zh, hi...) : `1,500` = 1500 ;
- le point reste accepté partout.
La langue des nombres est celle du CHAPITRE (`manifest.locale`), posée par `engine_for(pack)`, jamais celle du pays.

## Seconde partie (S3) : tous les écrans, le lecteur de capsules et les textes du serveur
- **Écrans d'expert de l'enseignant** traduits : préparation d'un chapitre, analyse d'un document, file « À valider », référentiel, reformulations d'indices, analyse d'une réponse, journal d'administration, fiche élève détaillée (et sa version élève), retour de connexion par l'ENT. Plus aucun texte en dur dans les pages (`frontend/src/i18n/*.ts`).
- **Lecteur de capsules** (`frontend/public/capsules/lecteur.html`) : dictionnaire intégré (fr, en, ar) ; la langue lui est envoyée par l'application avec la brique (`{type: "capsule:brique", locale}`), sinon `?lang=`, sinon celle du navigateur. Sens de lecture de droite à gauche pour l'arabe (styles en propriétés logiques). Le contenu de la capsule reste dans la langue du chapitre.
- **Textes du serveur** : catalogue `backend/app/i18n/catalog.py` (clé → français, anglais, arabe) et `tr("cle", n=…)` (`app/i18n/messages.py`). La langue est celle de la requête : l'interface envoie `Accept-Language` avec la langue choisie ; un intergiciel la pose pour la durée de la requête ; hors requête (ligne de commande, tâches de nuit), le français. Sont traduits : l'échelle d'indices et la vérification ligne par ligne du tuteur, les messages du moteur (« aucune solution », réponse illisible…), « Ta prochaine étape » (élève et enseignant), les explications de maîtrise, les décisions du tuteur, les états et le résumé de « Mon parcours », les aides des conseils à l'enseignant, les raisons de la file « À valider » et les erreurs du tuteur.
- **Le moteur ne compare plus de texte** : un message porte un code stable (`message_code` : `no_answer`, `unreadable_line`…), le texte est traduit à part.
- **Textes enregistrés** (justification d'une décision du tuteur, explication de maîtrise, texte d'un indice dans une trace) : écrits dans la langue de l'établissement (`locale.ui`), quel que soit l'élève dont l'action a déclenché le recalcul ; une trace ne se réécrit pas.
- **Modèles de langue** : les consignes restent en français (langue source). Pour les réponses lues en direct par une personne (explication d'un indice, explication d'une remédiation), une consigne de langue est ajoutée selon la langue de la requête. L'extraction, les capsules et les reformulations de nuit restent dans la langue du chapitre.
- Tests : `test_i18n.py` vérifie le catalogue (français et anglais présents, mêmes variables dans chaque langue), le choix de langue par requête, le tuteur en anglais et en arabe, et la consigne de langue des modèles.

- Par défaut, les trois langues (fr, en, ar) sont proposées partout ; un pays ou un établissement restreint la liste avec `locales.available`. La page de connexion propose donc les mêmes langues qu'après la connexion.


## Langue du cours : l'IA et le tuteur suivent la langue de l'enseignant
- Pas de traduction des énoncés : l'enseignant téléverse son cours dans la langue de sa classe (arabe, anglais, français) et tout ce qui en découle est produit dans cette langue.
- Langue détectée sur le texte (`app/i18n/detect.py` : écriture arabe, sinon mots-outils anglais ou français), sans réglage.
- **IA** (`in_content_language`, `app/llm/provider.py`) : les consignes restent en français, mais si le cours fourni au modèle (document, passages, indice) est en arabe ou en anglais, le modèle doit rédiger TOUTE sa réponse dans cette langue et recopier les citations sans les traduire. Vaut pour l'analyse du document (notions, compétences, méthodes, exercices proposés), les capsules (situation, règles, démonstration, activités, quiz), les reformulations d'indices et les explications pour l'élève. Un cours en français ne change rien (mêmes réponses en cache).
- **Tuteur** : il parle la langue du chapitre, quelle que soit la langue de l'interface (indices, vérification ligne par ligne, solution, textes enregistrés dans l'historique). Langue du chapitre : celle de ses textes (titre, énoncés, indices), sinon `manifest.locale`.
- **Affichage** : énoncés et indices en `dir="auto"` (un énoncé arabe s'affiche de droite à gauche même dans une interface en français) ; une capsule rédigée en arabe ouvre le lecteur en arabe.

## Reste à faire
- Générer de nouveaux exercices à partir du cours (aujourd'hui l'IA repère les exercices du document et prépare les capsules) : ils suivront la même règle de langue.
- Messages d'erreur d'administration et de préparation (côté enseignant et responsable) : encore en français.
