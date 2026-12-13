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

## Points ouverts (à trancher avec l'enseignant partenaire)

| # | Question | Proposition par défaut |
|---|---|---|
| O2 | Le cours et le contrôle fournis sont-ils remplacés par de vrais supports anonymisés ? | Oui si possible : le pack actuel sert alors de référence pour mesurer l'extraction. |
| O3 | Le tuteur agit-il seul ou chaque recommandation est-elle validée par l'enseignant ? | Seul pour la démo, avec une option « validation enseignant » (F5.6). |
| O4 | Fournisseur LLM initial. | API d'un fournisseur commercial pendant le PoC, interface prête pour un modèle local. |
| O5 | Seuils de la politique de maîtrise (poids, fenêtre, seuil de 6). | Valeurs de `mastery_policy.yaml` v1, à ajuster après relecture par un enseignant. |
| O6 | Analyse des justifications rédigées (« Justifier ») et des droites graduées dessinées à main levée. | Hors PoC (extension IA ultérieure) ; la droite graduée est saisie sous forme structurée. |
