# NEORYS — Décisions de cadrage et points ouverts

*Décembre 2026. Ce document trace les choix faits pendant la conception, pour qu'ils puissent être revus explicitement.*

## Décisions prises

| # | Décision | Raison |
|---|---|---|
| D1 | Le PoC est le **premier noyau de la plateforme**, pas une démo jetable. Une seule application, enrichie par phases (maquette → PoC opérationnel → squelette NEORYS). | Ne pas jeter le travail après la démonstration. |
| D2 | Le cœur = référentiel + modèle de l'élève + traces. Le tuteur est un service. | Éviter une application centrée sur un agent IA. |
| D3 | Compétences figées : **C1 à C6 du cahier des charges v1** (C1 identifier, C2 opérations équivalentes, C3 résoudre une équation, C4 relatifs et opérations inverses, C5 résoudre une inéquation, C6 interpréter et représenter). Le calcul sur les nombres relatifs « purs » devient le prérequis **P1** ; la vérification d'une solution est rattachée à C3 (critère) et à C6. | Trois listes différentes circulaient (message de cadrage, cahier des charges, proposition d'implémentation). |
| D4 | Élève A : écrit 3x = 20 + 5 et obtient **x = 25/3** (et non 25). | Cohérence mathématique : 3x = 25 donne 25/3. |
| D5 | Scénario à **trois** élèves : A (erreur de transposition, M01), B (bonne réponse sans étapes puis erreur de sens d'inégalité, M02), C (élève solide, une étourderie de notation, M05, hypothèse écartée). | Combine les scénarios des trois documents et montre les trois issues possibles d'une hypothèse : intervention directe, confirmation puis intervention, rejet. |
| D6 | Ajout des objets **Misconception** (erreur type) et **Evidence** (preuve) aux 15 objets métier. | Sans eux, le diagnostic finit dans du texte libre généré par l'IA. |
| D7 | Diagnostic **déterministe** : SymPy vérifie l'équivalence ligne à ligne, des transformations fautives cataloguées reconnaissent l'erreur. Le LLM explique, tranche les cas non reconnus et extrait les documents. | Crédibilité face à un établissement ; testabilité. |
| D8 | Maîtrise par **accumulation de preuves**, quatre états (non observée, fragile, en cours, maîtrisée). Bonne réponse finale seule = poids 1 ; question discriminante = poids 3 ; pas de maîtrise le jour d'une remédiation. | « Une réponse correcte ne suffit pas » (cadrage). |
| D9 | Le chapitre est un **pack de données** versionné ; la vérification propre à une discipline est un **moteur de domaine** derrière une interface commune. | Critère d'extensibilité : ajouter la géométrie sans réécrire le cœur. |
| D10 | Accès LLM derrière **une interface unique** : sorties structurées validées par schéma, prompts versionnés, journal des appels, tests de référence. | Pouvoir passer à un modèle local plus tard. |
| D11 | **Tranche verticale d'abord** : scénarios A, B, C de bout en bout (semaines 2 à 4) avec le pack saisi à la main ; l'extraction IA vient ensuite remplacer la saisie. | Le tuteur est la partie à plus forte valeur et la plus risquée ; il ne doit pas arriver en dernier. |
| D12 | Modules 2 (analyse des ressources) et 6 (évaluations) volontairement **simples** ; profondeur sur 3, 4 et 5. | Six modules en 8 à 10 semaines, c'est serré. |
| D13 | La maquette est construite **directement en React** avec les données de `expected_states.yaml`. | Elle devient la phase 1 de l'application unique. |
| D14 | Statuts de validation : `proposé`, `validé`, `à réviser`, **`rejeté`** (ajouté). | Le cahier v1 (F04) prévoit le rejet ; un objet rejeté est conservé pour l'audit. |
| D15 | Niveau : **3e (collège, cycle 4)**. Inéquations du type ax ⩾ b, solutions représentées sur une **droite graduée** (pas de notation en intervalles). C6 devient « représenter sur une droite graduée, vérifier, interpréter » ; M05 devient « borne mal représentée ». Équations : attendus de 4e (ax + b = cx + d, parenthèses) en révision. | Choix de Hafid ; programme de mathématiques du cycle 4 (3e : « résoudre analytiquement et graphiquement une inéquation du premier degré du type ax ⩾ b »). |
| D16 | Les éléments extraits par l'IA vivent dans une **zone de proposition** (`extracted_item`), distincte du référentiel. Valider = fusionner (rattacher à un objet existant ou créer un nouvel objet au statut `validé`, provenance `ai` + passage source). | Garantit RG-T03 par construction : rien de non validé ne peut alimenter le tuteur. Le référentiel ne contient pas de bruit IA en attente. |
| D17 | Les citations et les rapprochements proposés par l'IA sont **contrôlés par le code** : la citation doit être retrouvée dans le document (sinon « non sourcé »), le code proposé doit exister et désigner le bon type d'objet (sinon rapprochement lexical ou nouvel objet). | L'IA peut inventer une citation ou un code ; l'enseignant ne doit voir que des liens vérifiés. |
| D18 | Fournisseur LLM interchangeable : **Qwen local via Ollama** (`qwen3.5:9b`, repli `qwen3:4b`, extraction découpée par type d'élément et par morceau), **API compatible OpenAI** (offre gratuite) ou **API Claude** (`claude-opus-5-5`) ; mode **rejeu** par défaut, sans réseau. | Pas de crédit API au départ : le local est gratuit et garde les documents sur le poste. Démo et tests sans modèle ; mesure du vrai modèle sur demande (`eval-corpus --provider ollama`). Tranche O4. |
| D19 | Méthodes, exemples et exercices validés restent **rattachés à la ressource** ; ils ne créent pas encore d'objet du référentiel. | Pas d'objet « méthode » dans le modèle ; un exercice deviendra une activité quand le moteur de domaine pourra en calculer la solution (F05). |
| D20 | **Identité par Keycloak** : NEORYS est client OIDC d'un seul royaume ; les ENT et le GAR y sont branchés comme fournisseurs d'identité. Comptes, classes et cours créés à la connexion à partir des attributs ENT, sans saisie de l'enseignant ; on ne garde que l'identifiant opaque, l'UAI, le profil, les classes, les matières et un nom réduit. **Traces xAPI 1.0.3 pseudonymisées** écrites avec chaque trace, exportables pour pyBKT. | Un connecteur par ENT dans le code serait ingérable ; élèves mineurs (RGPD) ; un modèle appris (BKT, DKT) ne peut s'entraîner que sur des traces collectées dès maintenant. Voir docs/11. |
| D21 | Marchés prioritaires : Afrique, Asie, Amérique latine ; la France devient un pack pays parmi d'autres. | Document de référence v1.3, section 20. |
| D22 | Hiérarchie pays → organisation → établissement → année → classe → enseignement → chapitre, avec RLS par établissement. | Lot S0, docs/12. |
| D23 | Aucune règle de pays dans le code : packs pays versionnés ; CITE (ISCED 2011) comme pivot. Identifiants externes dans `external_ref`. | Ajouter un pays sans migration. |
| D24 | Réglages en cascade avec verrous, de la plateforme à la classe. | Un ministère impose, une école ajuste. |
| D25 | Module Administration natif ; aucune intégration obligatoire ; RosarioSIS seulement en adaptateur optionnel, non modifié. | Beaucoup d'établissements n'ont ni ENT ni logiciel de vie scolaire. |
| D26 | Hors connexion d'abord : traces en ajout seul, état dérivé recalculé, contenus signés descendants, un seul écrivain par donnée d'administration. | Réseau intermittent. |
| D27 | Moteur de domaine en deux versions : complète sur le serveur, légère dans le navigateur. | Correction hors connexion. |
| D28 | IA à paliers 0 à 3 ; NEORYS reste complet sans modèle. | Serveurs modestes, pas de budget d'API. |
| D29 | Rôles attribués sur un périmètre ; le code vérifie des droits nommés. | Une personne peut être enseignante ici et responsable là. |
| D30 | Une seule image, trois déploiements : nuage, serveur national ou régional, serveur d'établissement. | Hébergement imposé par certains pays. |
| D31 | Conseils à l'enseignant quand une part importante de la classe bute sur la même partie du cours ; aides choisies par l'enseignant, effet mesuré. | Demande de Hafid (v1.3, 9.6). |
| D32 | Priorité au socle, ouvert à tous les niveaux (CITE 0 à 8), toutes les matières et tous les pays ; contenus et packs pays plus tard. | Choix de Hafid du 16 décembre 2026. |

## Points ouverts (à trancher avec l'enseignant partenaire)

| # | Question | Proposition par défaut |
|---|---|---|
| O2 | Le cours et le contrôle fournis sont-ils remplacés par de vrais supports anonymisés ? | Oui si possible : le pack actuel sert alors de référence pour mesurer l'extraction. |
| O3 | Le tuteur agit-il seul ou chaque recommandation est-elle validée par l'enseignant ? | Seul pour la démo, avec une option « validation enseignant » (F5.6). |
| O4 | Fournisseur LLM initial. | Tranché par D18 : Qwen local par défaut, API compatible OpenAI ou Claude en option. |
| O5 | Seuils de la politique de maîtrise (poids, fenêtre, seuil de 6). | Valeurs de `mastery_policy.yaml` v1, à ajuster après relecture par un enseignant. |
| O6 | Analyse des justifications rédigées (« Justifier ») et des droites graduées dessinées à main levée. | Hors PoC (extension IA ultérieure) ; la droite graduée est saisie sous forme structurée. |
