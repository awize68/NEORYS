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

## Reste à faire (S3, seconde partie)
- Écrans d'expert de l'enseignant (préparation d'un chapitre, validation, référentiel, reformulations, fiche élève détaillée, analyse d'une réponse) et lecteur de capsules.
- Messages produits par le serveur (tuteur, conseils, recommandations, erreurs) et consignes des modèles de langue par langue.
- Contenus des chapitres : langue source et traductions par pack (avec S4).
