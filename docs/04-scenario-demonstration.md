# NEORYS — Scénario de démonstration pas à pas

*Version 0.1 — décembre 2026. Durée cible : 15 minutes. Public : équipe de direction et enseignants de mathématiques d'un établissement.*

## Ce que la démonstration doit faire comprendre

1. NEORYS part des documents ordinaires de l'enseignant.
2. L'enseignant garde la main : l'IA propose, l'enseignant valide.
3. Deux élèves qui se trompent ne reçoivent pas la même aide, parce que leurs erreurs ne sont pas les mêmes.
4. Le système est prudent : il formule des hypothèses, les vérifie et peut les écarter.
5. Tout est explicable : chaque état ou décision renvoie aux réponses et aux règles qui l'ont produit.

## Préparation

- Base réinitialisée avec le pack `maths-equations-inequations-1` et les données de `data/demo/` (une commande).
- Deux onglets : **enseignant** (Mme Martin) et **élève** (bascule entre Inès, Tom et Sami).
- Fichiers prêts à importer : `cours-equations.docx`, `controle-equations.docx`.
- Mode « LLM désactivable » prêt : si le réseau ou l'API fait défaut, les extractions et explications pré-enregistrées sont utilisées (critère A10 : démonstration rejouable).

Légende : **[Règle]** = calcul déterministe ; **[IA]** = proposition du modèle de langage ; **[Enseignant]** = décision humaine.

---

## Acte 1 — Comprendre les ressources de l'enseignant (3 min)

**Étape 1. Importer le cours.**
*Écran : Ressources.* Mme Martin dépose `cours-equations.docx`. L'état passe de « en attente » à « extraction » puis « extrait ».
- [Règle] Découpage du document en blocs (titres, paragraphes, tableaux).
- [IA] Extraction des notions, méthodes, exemples, objectifs, prérequis et compétences candidates.

**Étape 2. Montrer l'extraction sourcée.**
*Écran : Analyse du cours, deux colonnes.* On clique sur la notion « Règles de conservation de l'inégalité » : le passage du cours (§5) s'illumine à gauche. Chaque élément porte le badge **Proposé par l'IA**.
> Message : « Rien n'est inventé sans source, et rien n'est accepté sans vous. »

**Étape 3. Valider le référentiel.**
*Écran : Référentiel, file de validation.* Mme Martin valide C1 à C6, **corrige** le libellé de C4 et **rejette** une compétence en trop proposée par l'IA (par exemple « Utiliser la calculatrice »). Les badges passent à **Validé** ; la compétence rejetée reste visible, grisée, dans l'historique.
- [Enseignant] Trois décisions, journalisées.

**Étape 4. Montrer le graphe.**
*Écran : Référentiel, graphe.* C5 (inéquations) requiert C2 et C4 ; le prérequis P1 (nombres relatifs) est relié. On ouvre la fiche **C5** : critères observables, erreur type M02, intervention I02, activités E10, E12, E15 (discriminantes), question Q5 du contrôle.
> Message : « Chaque compétence est reliée à ce qui permet de la travailler et de la vérifier. »

## Acte 2 — Observer les élèves (4 min)

**Étape 5. Séance 1 : les mêmes six activités pour tous.**
*Écran : Espace élève.* On joue en direct une ou deux réponses, les autres sont préchargées.

**Inès** résout 3x + 5 = 20 et écrit :
```
3x + 5 = 20
3x = 20 + 5      ← rupture
3x = 25
x = 25/3
```
*Écran : Fiche élève › trace LE-A-01.* La ligne 2 est marquée en rouge.
- [Règle] L'ensemble des solutions passe de {5} à {25/3} : l'équivalence est rompue en ligne 1.
- [Règle] La transformation fautive « transposer sans changer le signe » appliquée à la ligne précédente reproduit exactement la ligne de l'élève : **erreur type M01 reconnue**.
> Message : « Ce n'est pas l'IA qui dit que c'est faux. C'est un calcul vérifiable. L'IA n'intervient que pour expliquer. »

**Tom** répond « 5 » à la même équation, sans étapes.
*Écran : Fiche élève Tom, C3.* Une preuve positive de poids 1 seulement.
> Message : « Une bonne réponse finale ne suffit pas à conclure qu'une compétence est acquise. »

Puis, sur −2x < 6, Tom écrit `x < 6/(−2)` puis `x < −3`.
- [Règle] Rupture en ligne 1 ; transformation fautive « diviser par un négatif sans changer le sens » : **M02 reconnue**.

**Sami** réussit tout, mais sur la droite graduée de 3x > 9, il représente la borne 3 comme incluse.
- [Règle] Sa représentation ne correspond pas à sa propre réponse x > 3 ; même borne, même côté, mais borne incluse : **M05 reconnue**.

**Étape 6. Le tableau de bord après la séance 1.**
*Écran : Vue classe.*

| | C1 | C2 | C3 | C4 | C5 | C6 |
|---|---|---|---|---|---|---|
| Inès | non observée | **fragile** | en cours | **fragile** | maîtrisée | en cours |
| Tom | non observée | en cours | maîtrisée | en cours | **fragile** | en cours |
| Sami | non observée | en cours | maîtrisée | en cours | maîtrisée | **fragile** |

Erreurs types de la classe : M01 (1 élève, 2 occurrences), M02 (1 élève), M05 (1 élève).
Bandeau : « C1 n'a pas encore été observée. Aucune activité discriminante n'existe pour C1. »
> Message : « Trois élèves, trois situations différentes, et aucune note globale. »

## Acte 3 — Adapter l'accompagnement (5 min)

**Étape 7. Les décisions du tuteur.**
*Écran : Panneau « décisions du tuteur ».*

| Élève | Hypothèse | Confiance | Décision | Pourquoi |
|---|---|---|---|---|
| Inès | M01 transposition sans changement de signe | **haute** (2 occurrences : E01, E06) | Intervention **I01 La balance** | Hypothèse confirmée : on remédie directement. |
| Tom | M02 sens de l'inégalité | **moyenne** (1 occurrence) | Question discriminante **E12** (−x ≤ 5) | Une seule erreur : on vérifie avant de remédier. |
| Sami | M05 borne mal représentée | **moyenne** (1 occurrence) | Question discriminante **V04** | Une seule erreur : on vérifie avant de remédier. |

- [Règle] Toutes ces décisions viennent de la politique du tuteur du pack. Le texte « Pourquoi » est produit par les règles.
> Message : « Le tuteur ne choisit que parmi des interventions validées par l'enseignant. »

**Étape 8. Inès : la balance.**
*Écran : Espace élève Inès.* Explication de l'intervention I01 (texte du catalogue, reformulé par l'IA à son niveau [IA]), schéma de la balance, puis R01 (x + 3 = 10) et R02 (2x + 4 = 12) guidés. Vérification : V01 (4x + 7 = 19) et V02 (x − 6 = −2), justes avec étapes.
- [Règle] Les deux vérifications sont réussies : M01 passe **en résolution**.
- *Fiche élève :* C2 et C4 passent de « fragile » à « en cours », et **pas** à « maîtrisée ».
> Message : « On ne déclare pas une compétence acquise le jour même de la remédiation. On reverra M01 à la prochaine séance. »

**Étape 9. Tom : l'hypothèse se confirme.**
*Écran : Espace élève Tom.* Sur −x ≤ 5, Tom écrit x ≤ −5.
- [Règle] M02 reconnue une deuxième fois : confiance **haute**, statut **confirmé**. Le tuteur enchaîne sur **I02** : droite numérique, exemples contrastés (R03 : tester x = 0 et x = −4 dans 2x < 6 et −2x < 6).
- Vérification : V03 (−5x ≥ 15 → x ≤ −3) juste ; E15 (vrai/faux) « faux », juste. M02 passe **en résolution**.

**Étape 10. Sami : l'hypothèse est écartée.**
Sami représente correctement x > −1 : borne −1 exclue, solutions à droite.
- [Règle] Diagnostic M05 **écarté** : probable étourderie. Aucune remédiation n'est déclenchée.
> Message : « Le système sait aussi dire qu'il s'est trompé de piste. C'est ce qui le rend digne de confiance. »

**Étape 11. Inès et Tom côte à côte.**
*Écran : comparaison des deux parcours.* Même chapitre, deux erreurs différentes, deux interventions différentes, deux vérifications différentes. C'est le cœur de la démonstration (critères A5, A6, A7).

## Acte 4 — Évaluer et observer la progression (3 min)

**Étape 12. Importer le contrôle.**
*Écran : Évaluations.* Mme Martin dépose `controle-equations.docx`.
- [IA] Découpage en 6 questions, barème lu, compétences proposées pour chaque question avec une justification (« Q5 : division par −3, changement de sens attendu → C5 ; représentation sur la droite graduée → C6 »).
- [Enseignant] Validation de la table ; affichage de la matrice de couverture (C5 et C6 pèsent le plus).

**Étape 13. Résultats du contrôle.**
Les réponses des trois élèves sont analysées par le même moteur.
- Inès réussit Q2 et Q3 (transpositions correctes) : M01 passe à **résolu**. Mais sur Q6 elle trouve x ≤ 45/6 sans conclure : **M07** ouverte (confiance moyenne), et le tuteur propose l'exercice E14.
- Tom réussit Q5 avec le changement de sens : M02 **résolu**.
- Sami réussit tout.

**Étape 14. Inès : une réussite ne suffit pas (séance 4).**
*Écran : Espace élève Inès, puis fiche élève.* Inès réussit E14 (3 € la séance, 20 € : « 6 séances au maximum »).
- [Règle] E14 est un exercice d'entraînement : sa réussite **ne suffit pas** à écarter l'hypothèse. M07 reste **ouverte** et le tuteur enchaîne sur l'activité de vérification **E16** (tickets de bus à 2 €, 15 €).
- Inès répond « 7 tickets au maximum » : M07 est **écartée**, sans remédiation.
> Message : « Une bonne réponse ne prouve pas la maîtrise. NEORYS demande une seconde preuve, ciblée, avant de conclure. »

**Étape 15. Le tableau de bord final.**

| | C1 | C2 | C3 | C4 | C5 | C6 |
|---|---|---|---|---|---|---|
| Inès | **maîtrisée** | **maîtrisée** | maîtrisée | **maîtrisée** | maîtrisée | en cours |
| Tom | en cours | en cours | maîtrisée | maîtrisée | **maîtrisée** | maîtrisée |
| Sami | en cours | en cours | maîtrisée | maîtrisée | maîtrisée | maîtrisée |

On clique sur « Inès › C2 › Pourquoi maîtrisée ? » : liste des preuves (deux erreurs M01 en séance 1, puis R01, R02, V01, V02 et Q2 réussies), poids cumulé, aucune erreur dans les trois dernières preuves, M01 résolue. Puis on ouvre le journal : chaque validation, diagnostic, décision et résultat est horodaté.
> Message de clôture : « NEORYS a compris le cours, structuré les compétences avec vous, identifié trois difficultés différentes, adapté l'aide, vérifié son effet, et vous rend compte de tout. Ajouter un chapitre de géométrie, c'est ajouter un nouveau pack, pas reconstruire l'application. »

---

## Annexe — Correspondance avec les critères de réussite

| Critère | Où dans la démo |
|---|---|
| Compréhension documentaire | Étapes 1 et 2 |
| Validation pédagogique | Étapes 3 et 12 |
| Référentiel (liens compétences ↔ activités) | Étape 4 |
| Analyse des erreurs (difficultés distinctes) | Étapes 5 et 6 |
| Adaptation (interventions différentes) | Étapes 7 à 11 |
| Suivi (mise à jour du profil) | Étapes 8, 13, 14 et 15 |
| Traçabilité | Étape 15 (journal, « Pourquoi ? ») |
| Extensibilité | Message de clôture ; démonstration technique optionnelle : chargement d'un second pack |

## Annexe — Plan B

- API LLM indisponible : extractions et explications pré-enregistrées (marquées « rejouées »).
- Saisie en direct trop lente : toutes les traces de `learning_events.yaml` peuvent être rejouées séance par séance avec un bouton « Rejouer la séance ».
- Les états attendus à chaque étape sont ceux de `data/demo/expected_states.yaml` ; un test automatique garantit que l'application les reproduit.
