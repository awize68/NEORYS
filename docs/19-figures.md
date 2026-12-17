# Fenêtre « Figure » (JSXGraph)

Une fenêtre de construction géométrique dans « M'exercer ». Elle est **générique** : n'importe quel exercice de
n'importe quel chapitre peut en avoir une, et elle n'apparaît **que si l'exercice la prévoit** (champ `figure`
de l'activité, rédigé ou validé par l'enseignant). Bibliothèque : **JSXGraph** (licence MIT ou LGPL, légère,
utilisable hors connexion), chargée seulement quand un exercice a une figure (262 Ko compressé, à part de
l'application). GeoGebra pourra être ajouté plus tard
comme option, selon sa licence.

## Ce que fait l'élève

Instruments (l'exercice choisit lesquels) : point, segment, droite, demi-droite, cercle, **compas** (report d'une
longueur), **équerre** (perpendiculaire), parallèle, milieu, intersection, gomme, annuler. Un point posé sur un
tracé y reste attaché ; posé sur deux tracés, c'est leur intersection. Sur quadrillage, les points libres
s'aimantent à la grille. Fonctionne au doigt sur téléphone.

## Format d'une figure (pack, `activities.yaml`)

```yaml
- id: F01
  type: construction            # la réponse de l'élève EST la figure
  input_mode: figure
  statement: "Construis le point A', symétrique du point A par rapport à la droite (d)."
  figure:
    board: { bbox: [-1, 9, 11, -1], grid: true, snap: 0.5 }
    given:                      # objets donnés (fixes)
      - { id: A, kind: point, at: [2, 5] }
      - { id: d, kind: line, through: [[5, 0], [5, 8]], label: "(d)" }
    tools: [point, segment, line, perpendicular, circle, compass, intersection, delete]
    construction:               # construction de référence, avec la phrase de chaque étape
      - { id: p, kind: perpendicular, to: d, through: A, say: "Je trace la perpendiculaire à (d) passant par A." }
      - { id: H, kind: intersection, of: [p, d], say: "Elle coupe (d) en H." }
      - { id: c, kind: circle, center: H, through: A, say: "Compas en H, ouvert jusqu'à A." }
      - { id: Ap, kind: intersection, of: [p, c], other_than: A, label: "A'", say: "J'obtiens A'." }
    answer: [Ap]                # ce que la figure de l'élève doit contenir
    mistakes:                   # erreurs types reconnues sur la figure
      - { misconception: MG2, match: p, relation: lies_on }
```

Objets : `point`, `line`, `segment`, `ray`, `circle` (centre + point, rayon, ou `radius_of` pour le compas),
`polygon`, `perpendicular`, `parallel`, `midpoint`, `perpendicular_bisector`, `intersection`, `reflection`
(axiale ou centrale), `rotation`, `translation`. De quoi couvrir la 6e (symétrie axiale, médiatrice), la 5e
(symétrie centrale, triangles), la 4e (translations, rotations). Stockée en base dans `activity_domain_payload`
(moteur `figure`).

## Vérification (serveur, `app/figures`)

- La construction de référence est **rejouée** par le serveur (géométrie exacte, tolérance réglable, 0,05 unité
  par défaut). La figure de l'élève est juste si elle contient chaque objet de `answer`, **quel que soit le chemin**
  (compas, quadrillage, autre construction juste). Une droite attendue accepte une droite, un segment ou une
  demi-droite posés dessus.
- **Erreurs types** : une construction fautive connue (`mistakes`) dont l'élève a obtenu le point (`same`) ou sur
  laquelle il a posé son point (`lies_on`). Démo : axe penché traité comme vertical ou horizontal (MG1), distance à
  l'axe non conservée (MG2). Elles alimentent diagnostics, maîtrise et recommandations comme en algèbre.
- Le cœur est **indépendant du moteur de domaine** : `DomainEngine.__init_subclass__` ajoute la vérification des
  constructions à tout moteur (algèbre comprise). Au chargement du pack, chaque figure est contrôlée : la
  construction se rejoue, la réponse en fait partie, aucune erreur type ne donne la bonne réponse, les outils existent.
- L'élève ne reçoit **jamais** la construction de référence ni les erreurs types : seulement le plateau, les objets
  donnés et les instruments.

## Tuteur

| Niveau | Exercice de construction |
|---|---|
| 1 Relance | Question de l'échelle (pack `hints.yaml`), choisie selon l'erreur type reconnue. |
| 2 Où regarder | Calculé : combien d'éléments attendus sont justes, puis **la prochaine étape de la construction que la figure ne contient pas encore**. |
| 3 La règle | Règle et fiche méthode. |
| 4 Exemple semblable | **Construction semblable montrée pas à pas** sur un plateau (étape précédente / suivante). Jamais celle de l'exercice : le pack est refusé si l'exemple reprend les objets donnés d'un exercice. |
| Solution | Après les indices ou en cas de blocage : la construction de l'exercice, pas à pas, puis un exercice jumeau à refaire seul. |

## Hors connexion

Le plateau et les instruments marchent sans réseau (JSXGraph est gardé par le service worker au téléchargement du
chapitre), ainsi que les indices préparés. La correction d'une construction est faite au retour du réseau.

## Démo

`python -m app.cli demo-geometry` ajoute, **sans rien effacer**, la classe « 6e A (démo) », son professeur
**durand** et l'élève **lea**
(mot de passe de démonstration) et le chapitre « Symétrie axiale et médiatrice » (5 constructions : symétrique d'un
point sur quadrillage, d'un segment, axe penché, médiatrice au compas, sans quadrillage). `reset-demo` le fait aussi.

## Reste à faire

- Écran enseignant pour dessiner une figure d'exercice (aujourd'hui : YAML du pack, ou proposition par l'IA à
  valider dans un lot suivant).
- Figures d'appui dans les exercices d'algèbre (courbes, droite graduée), lecture seule.
- Vérification hors connexion des constructions (version légère dans le navigateur).
