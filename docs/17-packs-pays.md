# 17 — Packs pays (lot S4)

Référence : document de référence v1.3, sections 20.4 et 20.14. Aucune règle propre à un pays n'est écrite dans le
code (décision D23) : tout ce qui varie d'un système éducatif à l'autre vit dans un **pack pays**, un dossier versionné
de fichiers YAML, validé avant d'être utilisé. Ce lot ne produit aucun contenu nouveau : il pose le format, le pack
générique et le pack France extrait de ce qui existait.

## Format (`data/country-packs/<code>/`)

| Fichier | Contenu |
|---|---|
| `pack.yaml` | code, version, nom, pays (ISO 3166-1, vide pour le générique), langues, types d'établissement |
| `structure.yaml` | niveaux, de la petite enfance au doctorat, chacun rattaché à la **CITE 2011** (0 à 8), pivot entre pays |
| `subjects.yaml` | catalogue des matières ; matières par niveau (un niveau absent reçoit tout le catalogue) |
| `grading.yaml` | barème : pourcentage, points (/20…), lettres ou compétences ; seuil de réussite |
| `calendar.yaml` | mois de rentrée et périodes (trimestres, semestres) ; vide : calendrier libre |
| `legal.yaml` | profil légal : âge du consentement parental, durée de conservation, hébergement, API d'IA étrangères, autorité ; `to_confirm` tant qu'un juriste du pays ne l'a pas validé |
| `curriculum.yaml` | programme : attendus (niveau, matière, libellé) et compétences des packs chapitres qui les couvrent |
| `settings.yaml` | facultatif : valeurs de réglages fixées par le pays (clés de `app/tenancy/settings.py`) |

Schéma : `backend/app/country_packs/schema.py` (champ inconnu refusé). Validation :
`python -m app.cli validate-country-pack [code|dossier]` vérifie le format, la cohérence (niveaux et matières
cités, attendus en double, réglages connus, barème complet) et le programme (chaque compétence citée existe dans
un pack chapitre livré).

## Packs livrés
- **`generic`** : s'applique tant qu'aucun pack n'est choisi pour un pays. Niveaux CITE 0 à 8 aux noms neutres,
  catalogue de matières courant, barème en pourcentage, calendrier libre, profil légal aligné sur le RGPD. Une
  école primaire, un collège ou une université peuvent démarrer sans attendre le pack de leur pays.
- **`fr`** : de la petite section au doctorat, matières par niveau (primaire et collège), barème sur 20, trois
  trimestres, RGPD et loi Informatique et libertés (CNIL), extrait du programme de mathématiques du cycle 4.

## Dans la cascade de réglages
Ordre : plateforme → **pack du pays** (ou générique) → pays → organisations → établissement → classe. Le pack
fournit `levels.catalog` (avec la CITE de chaque niveau), `subjects.catalog`, `locales.available` et les valeurs de
`settings.yaml`. Un établissement garde la main : ses propres niveaux ou matières remplacent ceux du pack. L'écran
d'administration montre d'où vient chaque valeur (`pack:fr@1.0`).

Choisir le pack d'un pays (le pack doit être valide et être celui de ce pays) :
`python -m app.cli set-country-pack FR fr` ; retour au pack générique : `python -m app.cli set-country-pack FR`.

## Chapitres et programmes
Un pack chapitre n'appartient à aucun pays : il déclare ses compétences, et chaque programme déclare, attendu par
attendu, quelles compétences le couvrent. Le chapitre « équations et inéquations » est ainsi rattaché au programme
générique (CITE 2) et au programme français (4e et 3e).
- `GET /api/country-packs` : packs disponibles et pays qui les utilisent.
- `GET /api/country-packs/{code}` : niveaux, matières, barème, calendrier, profil légal, attendus et leur couverture.
- `GET /api/country-packs/chapters/{chapitre}` : programmes dans lesquels un chapitre sert.

## Reste à faire
- Signature des packs avant diffusion, écran d'administration des packs pays.
- Traductions propres à un pays dans les packs chapitres (contextes d'énoncés, monnaie, noms), avec les contenus.
- Remplacer les niveaux « 4e » et « 5e » des prérequis des chapitres par des références à la structure du pack.
