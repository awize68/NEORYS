# 13 — Module Administration (lot S1)

Écran **Mon établissement** (`/etablissement`, menu Outils du responsable) et API `/api/administration`.
Chaque route vérifie un droit nommé sur l'établissement visé (`institution.manage`, `classes.manage`,
`users.manage`, `users.import`, `settings.manage`) ; un administrateur de réseau passe `?institution_id=`.

- **Années scolaires** : ouvrir une année l'active et archive la précédente.
- **Matières** : catalogue = réglage `subjects.catalog` (cascade pays → réseau → établissement, verrouillable).
- **Classes** : nom, niveau libre (code du pack pays plus tard), rattachées à l'année active.
- **Enseignements** : classe × matière × un ou plusieurs enseignants (`course_teacher`) ; le pack de la matière
  est rattaché s'il existe ; les co-enseignants voient le cours.
- **Comptes sans e-mail** : identifiant `prenom.nom` et code de 6 caractères lisibles, affiché une seule fois.
  « Nouveau code » : le responsable pour tous, l'enseignant pour les élèves de ses classes.
- **Import CSV** : séparateur détecté (`;` `,` tabulation), colonnes reconnues en français, anglais, espagnol,
  portugais (et quelques intitulés arabes) ; aperçu sans écriture, correspondance modifiable ; classes absentes
  créées ; un **matricule** déjà connu (`external_ref` système `sis:id`) met à jour le compte au lieu de le
  dupliquer.
- **Cartes de connexion** : imprimables, avec un QR code qui ouvre la page de connexion, identifiant pré-rempli.
