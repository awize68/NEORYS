# Corpus de test : supports d'enseignants de 3e

Ce corpus remplace, pour le PoC, les documents qu'apporterait un enseignant partenaire. Il sert à **tester et mesurer** l'import et l'analyse IA des ressources (module 2) et des évaluations (module 6).

Tous les documents sont **originaux et fictifs** : enseignants, élèves et situations sont inventés. Ils sont écrits comme de vrais supports de collège (cours à coller, fiche méthode, diaporama, activité, fiche d'exercices, contrôle), dans des formats et des mises en page variés. Leur contenu suit le programme de mathématiques du cycle 4 **en vigueur en 3e en 2026-2027** : le nouveau programme publié au BO n° 10 du 5 mars 2026 ne s'appliquera en 3e qu'à la rentrée 2028. Aucun contenu protégé (manuel, sujet de brevet, ressource Eduscol) n'a été recopié.

## Contenu

### Chapitre 1 : équations et inéquations du premier degré

Référentiel : [`data/packs/maths-equations-inequations-1`](../packs/maths-equations-inequations-1) (C1 à C6, K01 à K13, P1 à P4, M01 à M08).

| Document | Format | Type | Enseignant fictif | Ce que le document teste |
|---|---|---|---|---|
| `eq01-cours-structure.docx` | DOCX | cours | Mme Roux | encadrés en tableaux, **équations Word (OMML)**, images de droites graduées, numérotation P1 à P5 homonyme des prérequis |
| `eq02-fiche-methode-inequations.pdf` | PDF | fiche méthode | M. Garnier | mise en page en tableaux et en deux colonnes, **erreur type absente du catalogue** (à proposer) |
| `eq03-diaporama-inequations.pptx` | PPTX | diaporama | Mme Benali | information pédagogique dans les **notes du présentateur**, formes, tableau PowerPoint |
| `eq04-cours-activite-balance.docx` | DOCX | activité + bilan | M. Lefèvre | ton informel, **cours à trous**, tirets à la place du signe moins, **aucune inéquation** (précision) |
| `eq05-fiche-exercices.pdf` | PDF (export Word) | exercices | Mme Roux | plusieurs questions par ligne, exercice coupé par un saut de page, résolution fausse à analyser |
| `eq06-evaluation-sujet-A.docx` et `.pdf` | DOCX et PDF | évaluation | M. Garnier | barème à deux niveaux, QCM en tableau, **grille du socle** (Calculer, Modéliser… ≠ C1 à C6), bonus hors total |
| `eq07-interro-scannee.pdf` | PDF image | évaluation | M. Garnier | **scan sans couche texte** : le PoC doit afficher un échec clair |

### Chapitre 2 : fonctions linéaires et affines (test d'extensibilité)

Référentiel : [`fonctions-lineaires-affines/referentiel-reference.yaml`](fonctions-lineaires-affines/referentiel-reference.yaml) (FC1 à FC6, FK01 à FK15, FP1 à FP5, FM01 à FM08). Ce n'est pas encore un pack complet : il ne contient que ce qu'il faut pour mesurer l'extraction. Trois de ses prérequis pointent vers le pack des équations (`external_competency_ref`).

| Document | Format | Type | Enseignant fictif | Ce que le document teste |
|---|---|---|---|---|
| `fn01-cours-fonctions.docx` | DOCX | cours | Mme Roux | même mise en page qu'`eq01` sur un autre chapitre ; fractions OMML qu'une lecture naïve aplatit |
| `fn02-fiche-exercices-fonctions.pdf` | PDF | exercices | M. Garnier | questions qui reposent sur un graphique, exercice à cheval sur deux chapitres |
| `fn03-evaluation-fonctions.docx` | DOCX | évaluation | Mme Benali | barème avec décimales (« 1,5 pt »), courbe à lire, repère vierge |

## Vérité terrain

Chaque document a un fichier `verite-terrain/<document>.yaml`, écrit à la main. Il décrit ce qu'une extraction parfaite doit trouver.

```yaml
document:
  fichier: …                 # ou une liste si le même contenu existe en deux formats
  type: cours | fiche_methode | diaporama | activite | exercices | evaluation
  referentiel: …             # pack ou référentiel de rattachement
  texte_extractible: true    # false pour un scan
  total_points: 20           # évaluations
  particularites: [ … ]      # ce qui rend ce document difficile à analyser
attendu:
  objectifs:          [ { passage, competences } ]
  notions:            [ { ref: K07, passage: "…" } ]     # OBLIGATOIRES : comptent dans le rappel
  notions_optionnelles: [ K11 ]                           # acceptées sans pénalité, non exigées
  notions_nouvelles:  [ { libelle, passage, commentaire } ]  # absentes du référentiel : à proposer comme nouvel objet
  competences:        [ { ref: C5, role: main|secondary, passage } ]
  prerequis:          [ { ref: P1, passage } ]
  prerequis_optionnels: [ … ]
  erreurs_types:      [ { ref: M02, passage } ]
  erreurs_types_optionnelles: [ … ]
  erreurs_types_nouvelles: [ { libelle, passage, exemple, competences, commentaire } ]
  methodes:           [ { libelle, passage } ]
  exemples_resolus:   [ { type, math, reponse } ]
  items:              # exercices ou questions, avec sous_items, points, competences, erreurs_discriminees
ne_doit_pas_etre_extrait:
  - { texte, raison }       # pièges : ce qui ressemble à un objet pédagogique mais n'en est pas un
```

- `passage` est un extrait **littéral** du document. Il sert à vérifier la provenance (F2.4, RG-M2-02) : un élément extrait doit pointer vers ce passage, ou vers un bloc qui le contient.
- Les items portent une expression SymPy (`math`) et la réponse attendue. Les types `equation`, `inequation`, `verification`, `calcul`, `antecedents` et `affine_deux_points` sont vérifiés automatiquement.

## Mesurer une extraction

On propose les mesures suivantes, par document puis en moyenne :

| Mesure | Calcul |
|---|---|
| **Rappel** (notions, compétences, prérequis, erreurs types) | éléments obligatoires retrouvés ÷ éléments obligatoires |
| **Précision** | éléments proposés qui sont obligatoires **ou** optionnels ÷ éléments proposés |
| **Provenance** | éléments retrouvés dont le passage source contient le `passage` attendu ÷ éléments retrouvés |
| **Découpage** (évaluations) | questions détectées avec le bon numéro et les bons points ÷ questions attendues ; la somme des points doit égaler `total_points` |
| **Mapping question → compétences** (module 6) | rappel et précision sur les couples (question, compétence principale) |
| **Pièges** | nombre d'éléments de `ne_doit_pas_etre_extrait` créés à tort (objectif : 0) |
| **Nouveaux objets** | les `*_nouvelles` sont-elles proposées (statut « proposé », provenance IA) ? |

Cibles indicatives pour la démonstration : rappel ≥ 0,8 et précision ≥ 0,8 sur les compétences, zéro piège, échec explicite sur `eq07`.

## Outils

```bash
pip install -r tools/corpus/requirements.txt
python tools/corpus/check_corpus.py      # vérifie passages, références, réponses (SymPy) et barèmes
python tools/corpus/build_corpus.py      # régénère les documents (LibreOffice requis pour les PDF exportés de Word)
python tools/corpus/check_corpus.py --show-text data/corpus/equations-inequations/documents/eq03-diaporama-inequations.pptx
```

Les documents sont versionnés : on ne régénère qu'après avoir modifié leur contenu dans `tools/corpus/docs_*.py`, puis on relance `check_corpus.py`.

Pour voir les équations Word de `eq01` et `fn01` dans LibreOffice, il faut le module LibreOffice Math (`libreoffice-math`). Sans lui, elles n'apparaissent pas à l'écran, mais elles sont bien dans le fichier.

## Sources

- Programme de mathématiques du cycle 4 en vigueur en 3e et repères de progressivité ; ressources d'accompagnement du cycle 4 sur Eduscol : <https://eduscol.education.gouv.fr/5736/ressources-d-accompagnement-du-programme-de-mathematiques-au-cycle-4>
- Programme publié au BO n° 10 du 5 mars 2026 (entrée en vigueur en 3e à la rentrée 2028) : <https://www.education.gouv.fr/bo/2026/Hebdo10/MENE2602912A>. Il garde, pour la 3e, la résolution analytique et graphique des inéquations du type ax ⩾ b et les fonctions linéaires et affines.
