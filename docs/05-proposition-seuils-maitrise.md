# Proposition de seuils de maîtrise (PROVISOIRE)

> **Statut : proposition provisoire, non validée par un enseignant.**
> Elle répond au point ouvert **O5** de [00-decisions.md](00-decisions.md) en l'absence d'enseignant partenaire.
> Elle s'appuie sur la littérature (*knowledge tracing*, *mastery learning*) et sur un rejeu du scénario de démonstration.
> Elle ne modifie pas `mastery_policy.yaml`. Toute valeur ci-dessous doit être relue par un professeur de mathématiques avant usage réel.

## 1. Ce que fait la politique actuelle (v1)

`data/packs/maths-equations-inequations-1/mastery_policy.yaml` déclare une compétence **maîtrisée** quand, dans la fenêtre des 6 dernières preuves :

- la somme des poids positifs est **au moins 6** ;
- il y a **au moins une** preuve forte (activité discriminante ou de vérification réussie, poids 3) ;
- il n'y a **aucune preuve négative parmi les 3 dernières** ;
- aucun diagnostic n'est « en cours de résolution » sur la compétence.

C'est une règle par **accumulation de preuves**, déterministe et explicable. Elle se rapproche des critères « N réponses correctes consécutives » (*N-consecutive correct*, N-CCR) étudiés dans la littérature, avec des poids.

**Faiblesse repérée.** Avec ces poids, **deux** réussites discriminantes suffisent (3 + 3 = 6) et la règle « pas d'erreur parmi les 3 dernières » est satisfaite dès 2 preuves. Le critère effectif minimal est donc un « 2 correctes consécutives », en dessous de ce que la littérature recommande (voir § 2).

## 2. Ce que dit la littérature

| Source | Résultat utile pour NEORYS |
|---|---|
| Bloom (1968), *Learning for Mastery* ; Guskey (2010), *Lessons of Mastery Learning* | La pédagogie de la maîtrise fixe un critère élevé (souvent 80 à 90 % de réussite à une évaluation formative) avant de passer à la suite, avec remédiation puis **seconde évaluation**. C'est l'origine du couple « intervention puis vérification » déjà présent dans NEORYS. |
| Corbett et Anderson (1995), *Knowledge tracing* (BKT) | Modèle bayésien à connaissance binaire ; maîtrise déclarée quand P(connaissance) ≥ **0,95**. Seuil devenu la convention des tuteurs intelligents (*Cognitive Tutor*). Le modèle demande d'estimer 4 paramètres par compétence à partir de données, ce que le PoC n'a pas. |
| Kelly, Wang, Thompson et Heffernan (EDM 2015), *Defining Mastery: Knowledge Tracing Versus N-Consecutive Correct Responses* | **3 réponses correctes consécutives** suffisent pour prédire la réussite des questions suivantes (80 % des élèves qui atteignent 3-CCR réussissent les deux suivantes). Pour le **transfert**, **5-CCR** est nettement plus précis (environ 73 % contre 57 % pour 3-CCR et 54 % pour le BKT). |
| Pelánek et Řihák (UMAP 2017), *Experimental Analysis of Mastery Learning Criteria* ; Pelánek, *Conceptual Issues in Mastery Criteria* | Des critères simples (N-CCR, moyenne mobile exponentielle) donnent des décisions très proches de modèles plus complexes ; **le choix du seuil compte plus que le choix du modèle**. Le seuil 0,95 du BKT ne doit pas être lu comme « 95 % de certitude ». Il faut séparer le **niveau estimé** et **l'incertitude** (nombre de preuves) : c'est un compromis entre sur-entraînement et maîtrise déclarée trop tôt. |
| Beck et Gong (AIED 2013), *Wheel-spinning* | Un élève qui n'atteint pas la maîtrise après une dizaine d'essais « tourne en rond » : il faut une règle d'arrêt et un relais humain. NEORYS l'a déjà sous la forme du statut `escalated` (deux interventions sans succès). |
| Matayoshi, Cosyn, Uzun et Kurd-Misto (JEDM, 2025), essai randomisé sur deux seuils de maîtrise | Un seuil plus élevé réduit l'oubli ultérieur, mais l'écart diminue avec le temps et dépend de la difficulté et de la matière. |
| Zhang, Vanacore, Baker *et al.* (EDM 2025), *How Much Mastery is Enough Mastery?* | Le seuil 0,95 reste pertinent ; un seuil plus strict (0,98) est associé à une meilleure réussite à la leçon suivante. Étude corrélationnelle, à confirmer. |

**Ce qu'on en retient pour un PoC sans données :**

1. Garder une règle **explicable** (accumulation de preuves) plutôt qu'un BKT qu'on ne peut pas calibrer. C'est cohérent avec Pelánek : le seuil compte plus que le modèle.
2. Exiger **au moins 3 preuves positives consécutives** (3-CCR), dont au moins une **discriminante** ou de **vérification** (qui joue le rôle de la question de transfert de Kelly *et al.*).
3. Séparer **niveau** et **certitude** : une maîtrise acquise en une seule séance est moins sûre qu'une maîtrise confirmée plus tard (oubli, Matayoshi *et al.*).

## 3. Proposition provisoire

### 3.1 Modification minimale (recommandée pour la démonstration)

| Paramètre | v1 actuelle | Proposition | Justification |
|---|---|---|---|
| Somme des poids positifs dans la fenêtre | ≥ 6 | **≥ 6** (inchangé) | Le rejeu montre qu'un seuil de 7 ou plus retarde des maîtrises que le scénario juge légitimes (§ 4). |
| Preuves positives consécutives | « aucune négative parmi les 3 dernières » (satisfait dès 2 preuves) | **les 3 dernières preuves existent et sont positives** | Aligne la règle sur 3-CCR (Kelly *et al.*, 2015). |
| Preuve forte | ≥ 1 discriminante ou de vérification | **inchangé** | Rôle de la question de transfert. |
| Fenêtre | 6 | **inchangé** | Couvre au moins deux séances de 3 activités. |

**Impact mesuré sur le scénario de démonstration : aucun.** Le rejeu des 47 traces d'Inès, Tom et Sami donne exactement les mêmes états après chaque séance (voir § 4). On peut donc adopter cette règle sans toucher à `expected_states.yaml`.

### 3.2 Évolution à discuter avec un enseignant (non retenue pour la démonstration)

- **Maîtrise « à confirmer » puis « confirmée ».** La maîtrise atteinte dans une seule séance s'affiche « à confirmer ». Elle devient « confirmée » après une réussite discriminante lors d'une séance ultérieure, sur le modèle de `resolving` puis `resolved` des diagnostics. Cela traduit l'idée de 5-CCR pour le transfert sans allonger chaque séance. Ce changement ajoute un état visible et doit être validé par un enseignant.
- **Lien avec l'échelle du socle.** Les enseignants positionnent les élèves sur 4 niveaux (MI, MF, MS, TBM : voir la grille du document `eq06` du corpus). Une correspondance indicative pourrait être : *non observée* = pas de positionnement ; *fragile* ≈ MI ou MF ; *en cours d'acquisition* ≈ MF ; *maîtrisée à confirmer* ≈ MS ; *maîtrisée confirmée* ≈ TBM. **C'est une hypothèse à valider** : NEORYS ne produit aucune note ni aucun positionnement officiel (RG-M6-03).
- **Taux de réussite d'une évaluation.** Pour la synthèse du module 6, on peut afficher « réussie » à partir de **75 %** des points d'une compétence et « à reprendre » sous **50 %**. Ces seuils sont classiques en classe (et proches du critère de 80 % de Bloom), mais ils restent arbitraires.

## 4. Rejeu de sensibilité

Méthode : on rejoue les traces de `data/demo/learning_events.yaml` avec `tools/validate_pack.py`, en ne changeant que la règle de maîtrise. On compare ensuite les états avec `data/demo/expected_states.yaml`.

| Variante | États différents du scénario de référence |
|---|---|
| Règle 3-CCR (§ 3.1), seuil 6 | **aucun** |
| 3-CCR, seuil 5 | aucun |
| 3-CCR, seuil 7 | Inès : C5 maîtrisée seulement après S3 (au lieu de S1). Tom : C3 maîtrisée seulement après S3 (au lieu de S1). |
| 3-CCR, seuil 8 | Comme pour le seuil 7. En plus, Inès : C1 non maîtrisée en S4 ; Sami : C3 et C5 non maîtrisées en S1 et S2. |
| 3-CCR, seuil 9 | Comme pour le seuil 8. En plus, Tom et Sami : C4 non maîtrisée en S3 et S4. |

**Lecture.** Le seuil de 6 est le plus haut qui ne contredit pas le scénario, et la règle 3-CCR le rend plus exigeant sans rien casser. Avec un seuil de 7 ou plus, une compétence travaillée et réussie en une séance n'est plus jamais déclarée maîtrisée le jour même. C'est défendable (§ 3.2), mais il faudrait alors réécrire le scénario de démonstration.

Pour refaire ce rejeu, dans `tools/validate_pack.py`, fonction `mastery_state`, remplacer la condition de maîtrise par :

```python
if pos >= 6 and strong and len(evs) >= 3 and all(e["polarity"] > 0 for e in evs[-3:]) and not resolving_diag:
```

puis lancer `python tools/validate_pack.py` (sans `--write`).

## 5. Questions à poser au premier enseignant

1. Trois réussites d'affilée dont une « piège » (discriminante) : est-ce assez pour dire qu'un élève de 3e maîtrise la résolution d'une inéquation ?
2. Faut-il une confirmation lors d'une séance ultérieure avant d'afficher « maîtrisée » aux familles ou à l'élève ?
3. Une réponse juste sans étapes doit-elle compter (aujourd'hui elle pèse 1, contre 2 avec étapes) ?
4. La correspondance avec MI, MF, MS et TBM vous paraît-elle utile ou trompeuse ?

## Références

- Bloom, B. S. (1968). *Learning for Mastery*. Evaluation Comment, 1(2). UCLA.
- Guskey, T. R. (2010). Lessons of Mastery Learning. *Educational Leadership*, 68(2), 52-57.
- Corbett, A. T., & Anderson, J. R. (1995). Knowledge tracing: Modeling the acquisition of procedural knowledge. *User Modeling and User-Adapted Interaction*, 4, 253-278.
- Kelly, K., Wang, Y., Thompson, T., & Heffernan, N. (2015). Defining Mastery: Knowledge Tracing Versus N-Consecutive Correct Responses. *Proceedings of EDM 2015*, 630-631. <https://www.educationaldatamining.org/EDM2015/proceedings/poster630-631.pdf>
- Pelánek, R., & Řihák, J. (2017). Experimental Analysis of Mastery Learning Criteria. *Proceedings of UMAP 2017*, 156-163. <https://is.muni.cz/publication/1392193/en/Experimental-Analysis-of-Mastery-Learning-Criteria/Pelanek-Rihak>
- Pelánek, R. *Conceptual Issues in Mastery Criteria: Differentiating Uncertainty and Degrees of Knowledge*. <https://www.fi.muni.cz/~xpelanek/publications/mastery-modeling.pdf>
- Beck, J. E., & Gong, Y. (2013). Wheel-Spinning: Students Who Fail to Master a Skill. *Proceedings of AIED 2013*, 431-440.
- Matayoshi, J., Cosyn, E., Uzun, H., & Kurd-Misto, E. (2025). Using a Randomized Experiment to Compare Mastery Learning Thresholds. *Journal of Educational Data Mining*, 17(1), 308-336. <https://jedm.educationaldatamining.org/index.php/JEDM/article/view/900>
- Zhang, J., Vanacore, K., Baker, R. S., Ch, N., Mills, C., & Henkel, O. (2025). How Much Mastery is Enough Mastery? *Proceedings of EDM 2025*, 427-433. <https://educationaldatamining.org/edm2025/proceedings/2025.EDM.short-papers.4/2025.EDM.short-papers.4.pdf>
