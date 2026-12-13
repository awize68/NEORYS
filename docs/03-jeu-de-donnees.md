# NEORYS — Jeu de données pédagogique de référence

*Version 0.1 — décembre 2026. Description lisible des fichiers de `data/`. Les fichiers YAML font foi.*

## 1. Organisation

```
data/
├── packs/maths-equations-inequations-1/   # le PACK de chapitre (contenu disciplinaire)
│   ├── pack.yaml               manifeste : version, niveau, moteur de domaine
│   ├── course.md               cours complet (source des provenances documentaires)
│   ├── concepts.yaml           13 notions et leurs relations
│   ├── prerequisites.yaml      4 prérequis
│   ├── competencies.yaml       6 compétences (C1 à C6)
│   ├── misconceptions.yaml     8 erreurs types et leurs détecteurs
│   ├── interventions.yaml      7 interventions
│   ├── activities.yaml         27 activités : 15 d'entraînement, 3 de remédiation, 9 de vérification
│   ├── assessments.yaml        1 contrôle de 6 questions sur 20 points
│   └── mastery_policy.yaml     poids des preuves, états de maîtrise, politique du tuteur
└── demo/                                   # données de DÉMONSTRATION (hors pack)
    ├── institution.yaml        établissement, utilisateurs, classe, cours, ressources
    ├── learning_events.yaml    3 élèves fictifs, 4 séances, 47 traces avec leurs étapes
    ├── expected_states.yaml    GÉNÉRÉ : état attendu après chaque séance
    └── documents/              cours et contrôle au format DOCX, à importer dans la démo
```

Le pack est indépendant des élèves : il pourrait être réutilisé par n'importe quel établissement. Les données de démonstration référencent le pack par les codes (`C3`, `M01`, `E10`).

**Vérification.** `python tools/validate_pack.py` contrôle les références, vérifie avec SymPy chaque énoncé, solution, ligne de corrigé, représentation sur la droite graduée et réponse de contexte, puis rejoue les 47 traces et vérifie les erreurs détectées, les décisions du tuteur et, par non-régression, les états de maîtrise de `expected_states.yaml`. État actuel : **validation OK**.

## 2. Niveau et compétences

Niveau visé : **3e (collège, cycle 4)**. Conformément au programme, les inéquations sont du type ax ⩾ b (ou <, >, ≤) et leurs solutions sont représentées sur une droite graduée, sans notation d'intervalle. Les équations reprennent les attendus de 4e (ax + b = cx + d, parenthèses). Voir [00-decisions.md](00-decisions.md), décision D15.

| Code | Compétence | Requiert | Prérequis |
|---|---|---|---|
| C1 | Identifier les éléments d'une équation ou d'une inéquation | — | — |
| C2 | Effectuer des opérations équivalentes sur une équation | C1 | P1 |
| C3 | Résoudre une équation du premier degré | C2 | P2, P3 |
| C4 | Manipuler les nombres relatifs et les opérations inverses | C2 | P1 |
| C5 | Résoudre une inéquation du premier degré | C2, C4 | P1, P4 |
| C6 | Interpréter et représenter une solution | C3 | P4 |

Prérequis : **P1** calculer avec les nombres relatifs ; **P2** développer et réduire ; **P3** priorités opératoires ; **P4** comparer et placer des nombres sur une droite graduée.

## 3. Erreurs types

| Code | Erreur type | Exemple | Compétences | Détecteur | Intervention |
|---|---|---|---|---|---|
| M01 | Transposition sans changement de signe | 3x + 5 = 20 → 3x = 20 + 5 | C2, C4 | étape + réponse | I01, puis I03 |
| M02 | Division par un négatif sans changer le sens | −2x < 6 → x < −3 | C5 | étape + réponse | I02 |
| M03 | Soustraire le coefficient au lieu de diviser | 3x = 15 → x = 12 | C2, C4 | étape + réponse | I03 |
| M04 | Signe faux en divisant par un négatif | −3x = 6 → x = 2 | C4 | étape + réponse | I04 |
| M05 | Borne mal représentée sur la droite graduée | x > 3 avec la borne 3 incluse | C6 | représentation | I05 |
| M06 | Distributivité partielle | 2(x + 3) → 2x + 3 | C3 | étape | I06 |
| M07 | Solution non interprétée dans le contexte | x ≤ 15/2 sans conclure « 7 séances » | C6 | contexte | I07 |
| M08 | Inversion du quotient | 3x = 12 → x = 3/12 | C2, C4 | étape + réponse | I03 |

## 4. Interventions

| Code | Intervention | Type | Cible | Remédiation | Vérification |
|---|---|---|---|---|---|
| I01 | La balance en équilibre | représentation visuelle | M01 | R01, R02 | V01, V02 (avec étapes) |
| I02 | Droite numérique et exemples contrastés | exemples contrastés | M02 | R03 | V03, E15 |
| I03 | Opération inverse et vérification par substitution | explication | M01, M03, M08 | E09 | V05, V01 |
| I04 | Rappel de la règle des signes | rappel | M04 | — | V06 |
| I05 | Représenter les solutions sur une droite graduée | représentation visuelle | M05 | — | V04 |
| I06 | Flèches de distributivité | exercice guidé | M06 | E05 | V07 (avec étapes) |
| I07 | Revenir à la question posée | explication | M07 | — | V08 |

## 5. Activités

| Code | Énoncé | Solution | Compétences | Rôle | Discrimine |
|---|---|---|---|---|---|
| E01 | 3x + 5 = 20 | 5 | C2, C3 | entraînement | M01, M03 |
| E02 | x − 7 = 12 | 19 | C2, (C3) | entraînement | M01 |
| E03 | 4x = −12 | −3 | C3, C4 | entraînement | M03, M08 |
| E04 | 5x − 3 = 2x + 9 | 4 | C2, C3 | entraînement | M01 |
| E05 | 2(x + 3) = 14 | 4 | C3 | discriminante | M06 |
| E06 | −3x + 4 = 10 | −2 | C3, C4 | discriminante | M01, M04 |
| E07 | x/2 + 1 = 4 | 6 | C2, C3 | entraînement | M01, M08 |
| E08 | Identifier les éléments de 7x − 2 = 3x + 10 | — | C1 | entraînement | — |
| E09 | 3 est-il solution de 2x + 1 = x + 4 ? | oui | C6, (C3) | entraînement | — |
| E10 | −2x < 6 | x > −3 | C5 | discriminante | M02 |
| E11 | 4x ≥ −12, droite graduée | x ≥ −3 | C5, (C6) | entraînement | M05 |
| E12 | −x ≤ 5 | x ≥ −5 | C5 | discriminante | M02 |
| E13 | 3x > 9, droite graduée | x > 3 | C5, C6 | entraînement | M05 |
| E14 | 3 € la séance, budget 20 € | 6 séances | C1, (C5), C6 | entraînement | M07 |
| E15 | Vrai/faux : −4x > 8 ⇒ x > −2 | faux | C5 | discriminante | M02 |
| E16 | Ticket de bus à 2 €, budget 15 € | 7 tickets | C6, (C5) | vérification | M07 |
| R01 | Balance : x + 3 = 10 | 7 | C2 | remédiation | — |
| R02 | Balance : 2x + 4 = 12 | 4 | C2, (C4) | remédiation | — |
| R03 | Comparer 2x < 6 et −2x < 6 | x > −3 | C5 | remédiation | — |
| V01 | 4x + 7 = 19 | 3 | C2, (C3) | vérification | M01 |
| V02 | x − 6 = −2 | 4 | C2, C4 | vérification | M01 |
| V03 | −5x ≥ 15 | x ≤ −3 | C5 | vérification | M02 |
| V04 | Représenter x > −1 sur la droite graduée | borne −1 exclue, à droite | C6 | vérification | M05 |
| V05 | 6x = 18 | 3 | C2 | vérification | M03, M08 |
| V06 | −4x = 12 | −3 | C4 | vérification | M04 |
| V07 | 3(x − 2) = 9 | 5 | C3 | vérification | M06 |
| V08 | Location 4 €/h, budget 35 € | 8 heures | C6, (C5) | vérification | M07 |

*(Cx) = compétence secondaire. Chaque activité possède un corrigé ligne à ligne dans `activities.yaml`, vérifié par SymPy.*

## 6. Évaluation : contrôle n°1 (20 points, 45 minutes)

| Question | Énoncé | Points | Compétences | Discrimine |
|---|---|---|---|---|
| Q1 | Identifier les éléments de 4x + 1 = 2x − 5 | 2 | C1 | — |
| Q2 | 2x − 7 = 9 | 3 | C2, C3 | M01, M03, M08 |
| Q3 | 6 − 4x = −10 | 4 | C3, C4 | M01, M04 |
| Q4 | −1 est-il solution de 3x + 2 = −x − 2 ? | 2 | C6 | — |
| Q5 | −3x < 6, droite graduée | 5 | C5, C6 | M02, M05 |
| Q6 | Natation : 6 € la séance, au plus 45 € | 4 | C1, (C5), C6 | M07 |

Couverture : les six compétences sont évaluées ; C6 et C5 pèsent le plus (Q4, Q5, Q6).

## 7. Les trois élèves fictifs

| Élève | Profil construit | Ce que la démo montre |
|---|---|---|
| **A — Inès** | Fait « passer de l'autre côté » sans changer l'opération (M01), dans les équations. Bonne maîtrise du changement de sens. | Erreur répétée (2 fois) : confiance haute d'emblée, donc **intervention directe** (balance). |
| **B — Tom** | Résout bien les équations, parfois sans écrire les étapes. Ne change pas le sens de l'inégalité en divisant par un négatif (M02). | Une seule occurrence : le tuteur **vérifie d'abord l'hypothèse** avec une question discriminante, qui la confirme, puis intervient. Une bonne réponse sans étapes ne pèse que 1. |
| **C — Sami** | Élève solide. Représente une fois x > 3 avec la borne 3 incluse (M05). | La question discriminante est réussie : l'hypothèse est **écartée**, sans remédiation inutile. |

### Traces de la séance 1 (activités diagnostiques)

| Activité | Inès (A) | Tom (B) | Sami (C) |
|---|---|---|---|
| E01 3x + 5 = 20 | 3x = 20 + 5 ; 3x = 25 ; x = 25/3 → **M01** (ligne 1) | « 5 », sans étapes | correct, avec étapes |
| E03 4x = −12 | correct | correct | correct |
| E06 −3x + 4 = 10 | −3x = 10 + 4 ; x = −14/3 → **M01** | correct | correct |
| E10 −2x < 6 | x > −3, correct | x < 6/(−2) ; x < −3 → **M02** (ligne 1) | correct |
| E11 4x ≥ −12 | correct | correct | correct |
| E13 3x > 9 | « x > 3 », réponse seule | correct | x > 3 mais borne 3 incluse → **M05** |

### Séance 2 (tutorat), séance 3 (contrôle) et séance 4 (suivi d'Inès)

| | Inès (A) | Tom (B) | Sami (C) |
|---|---|---|---|
| Décision du tuteur après S1 | M01 confirmée (haute) → **I01 balance** | M02 ouverte (moyenne) → **E12 discriminante** | M05 ouverte (moyenne) → **V04 discriminante** |
| Séance 2 | R01, R02 réussies ; V01, V02 réussies → M01 **en résolution** | E12 : x ≤ −5 → M02 **confirmée** → I02 ; R03, V03, E15 réussies → **en résolution** | V04 réussie → M05 **écartée** |
| Contrôle (S3) | Q1 à Q5 justes ; Q6 sans conclusion → **M07** ouverte | tout juste | tout juste |
| Après S3 | M01 **résolue** ; M07 ouverte → le tuteur propose E14 | M02 **résolue** | rien à signaler |
| Suivi (S4) | E14 réussi : M07 **reste ouverte** (un exercice d'entraînement ne suffit pas) → vérification E16 réussie → M07 **écartée** | — | — |

### États de maîtrise calculés (extrait de `expected_states.yaml`)

| | C1 | C2 | C3 | C4 | C5 | C6 |
|---|---|---|---|---|---|---|
| **Inès** après S1 | non observée | fragile | en cours | fragile | maîtrisée | en cours |
| après S2 | non observée | en cours | en cours | en cours | maîtrisée | en cours |
| après S3 | en cours | maîtrisée | maîtrisée | maîtrisée | maîtrisée | fragile |
| après S4 | maîtrisée | maîtrisée | maîtrisée | maîtrisée | maîtrisée | en cours |
| **Tom** après S1 | non observée | en cours | maîtrisée | en cours | fragile | en cours |
| après S2 | non observée | en cours | maîtrisée | en cours | en cours | en cours |
| après S3 | en cours | en cours | maîtrisée | maîtrisée | maîtrisée | maîtrisée |
| **Sami** après S1 | non observée | en cours | maîtrisée | en cours | maîtrisée | fragile |
| après S2 | non observée | en cours | maîtrisée | en cours | maîtrisée | en cours |
| après S3 | en cours | en cours | maîtrisée | maîtrisée | maîtrisée | maîtrisée |

Lecture : après la remédiation (S2), aucune compétence visée par une remédiation n'est déclarée maîtrisée le jour même ; il faut la réussite au contrôle (S3) pour conclure. C1 n'est observée qu'au contrôle, d'où « non observée » auparavant : la séance 1 ne comportait aucune activité sur C1, et le pack n'a aucune activité discriminante pour C1. C'est exactement le type de trou de couverture que le module 3 doit signaler.

## 8. Limites connues du jeu de données

- Le cours et le contrôle ont été rédigés pour le PoC ; ils doivent être relus, ou remplacés par de vrais supports anonymisés, par un enseignant partenaire.
- Les justifications écrites (« Justifier ») ne sont pas analysées : seule la réponse vrai/faux l'est. L'analyse des justifications est une extension IA possible.
- La droite graduée est saisie sous une forme structurée (borne, borne incluse ou non, côté colorié), pas comme un dessin libre.
- Le barème du contrôle n'est pas calculé automatiquement dans le prototype ; la synthèse porte sur les compétences.
