# Connexion par l'ENT (Keycloak) et traces xAPI

*Décembre 2026. Point 4 de la feuille de route : identité par l'ENT, et traces au format xAPI dès le départ pour
préparer un modèle appris de la maîtrise (BKT, puis éventuellement DKT).*

## 1. Ce que voient les utilisateurs

- L'écran de connexion propose **« Se connecter avec l'ENT »** dès que la connexion ENT est configurée. Les comptes
  locaux (`martin`, `tom`, `sami`, `ines`, `admin`, mot de passe `demo`) restent disponibles en dessous.
- L'élève passe par la page de connexion de son ENT, puis arrive directement sur « Mon parcours ».
- **L'enseignant n'a rien à saisir.** À sa première connexion, il retrouve sa classe et un cours prêt (pack du
  chapitre, première séance) pour chaque classe et chaque discipline qu'il enseigne, dès qu'un pack de cette
  discipline est installé. Les élèves sont inscrits dans leur classe à leur propre connexion.
- « Se déconnecter » ferme aussi la session ENT. C'est indispensable sur un poste partagé de salle informatique :
  sinon l'élève suivant serait connecté sous le nom du précédent.
- Les parents sont acceptés depuis le lot Vie de classe (docs/28). Un profil non prévu (direction, vie scolaire) voit un message clair et un lien pour se déconnecter de l'ENT.

## 2. Architecture

```
ENT (OIDC, CAS, SAML)  ─┐
GAR (SAML, OIDC, CAS)  ─┼──>  Keycloak, royaume « neorys »  ──OIDC──>  NEORYS (API + interface)
ENT simulé (démo)      ─┘     (courtier d'identité)
```

NEORYS ne connaît qu'un seul fournisseur d'identité : le royaume `neorys` de Keycloak. Chaque ENT, ou le GAR, y est
branché comme **fournisseur d'identité** (fédération). Brancher un nouvel ENT se fait donc dans Keycloak, sans
toucher au code de NEORYS.

Flux (code d'autorisation + PKCE, client confidentiel), dans `backend/app/auth/oidc.py` :

1. `POST /api/auth/oidc/start` renvoie l'URL de Keycloak et un « jeton de flux » signé (vérificateur PKCE, `state`,
   `nonce`) que le navigateur garde le temps de l'aller-retour. Aucun état n'est stocké côté serveur.
2. Keycloak renvoie le navigateur sur `/connexion/ent?code=…&state=…`.
3. `POST /api/auth/oidc/exchange` vérifie le jeton de flux et le `state`, échange le code (secret du client +
   vérificateur), puis valide le jeton d'identité : signature par les clés publiques du royaume, émetteur, audience,
   expiration, `nonce`. NEORYS ouvre ensuite sa propre session (le même jeton que la connexion locale).

`OIDC_IDP_HINT` (par exemple `ent-demo`) envoie directement l'utilisateur vers son ENT, sans page Keycloak
intermédiaire.

## 3. Attributs reçus et minimisation (élèves mineurs, RGPD)

Le royaume `neorys` ne met dans le jeton d'identité que ces attributs (portée `basic` et mappeurs dédiés, aucune
autre portée) :

| Attribut du jeton | Origine dans le GAR | Usage dans NEORYS |
|---|---|---|
| `ent_ido` | IDO, identifiant opaque | Clé du compte (table `external_identity`). Seul lien avec l'ENT. |
| `ent_uai` | UAI | Établissement. Un établissement non inscrit (sans UAI dans NEORYS) est refusé. |
| `ent_profils` | PRO (`National_elv`, `National_ens`…) | Rôle : élève ou enseignant. Les autres profils sont refusés. |
| `ent_classes` | DIV (`3A##3e A`) | Classes : inscription de l'élève, cours de l'enseignant. |
| `ent_matieres` | P_MAT | Disciplines de l'enseignant : un cours par classe et par discipline ayant un pack. |
| `ent_civilite` | CIV | Nom d'affichage de l'enseignant (« M. Bernard »). |
| `given_name`, `family_name` | PRE, NOM | Nom d'affichage. Pour un élève : **prénom et initiale** (« Lina E. »). |

**Jamais conservés** : e-mail, date de naissance, identifiant national (INE), adresse, responsables légaux, mot de
passe. Un compte créé par l'ENT n'a pas de mot de passe NEORYS (`password_hash = "!ent"`, toujours refusé) et
n'apparaît pas dans la liste des comptes de démonstration.

Dans Keycloak même, le nom d'utilisateur importé est pseudonyme (`ent-demo.<sub>`), les attributs ENT ne sont
visibles et modifiables que par l'administrateur, et l'utilisateur ne peut rien modifier (profil utilisateur
déclaratif du royaume).

Réglages : `OIDC_STUDENT_NAME` (`prenom_initiale` par défaut, `prenom`, `complet`), `OIDC_ROLE_MAP` (profils
acceptés), `OIDC_DISCIPLINE_MAP` (matière ENT vers discipline NEORYS).

## 4. Ce que le compte reçoit à chaque connexion (`backend/app/services/provisioning.py`)

- **Retrouvé** par son identifiant opaque. Les comptes de démonstration sont reliés aux identifiants de l'ENT
  simulé (`ent_ido` dans `data/demo/institution.yaml`) : Tom connecté par l'ENT retrouve ses traces.
- **Créé** à la première connexion sinon : rôle, établissement, nom réduit.
- **Classes alignées sur l'ENT** : un élève qui change de classe dans l'ENT change de classe dans NEORYS (seules les
  classes venues de l'ENT sont concernées). Une classe inconnue est créée avec son libellé ENT.
- **Enseignant** : professeur principal de la classe s'il n'y en a pas ; cours créé s'il n'existe pas. Un cours déjà
  tenu par un collègue n'est pas modifié.
- Le nom d'un compte créé par l'ENT suit l'ENT. Un compte local relié garde son nom.

Limite connue : une classe ne contient que les élèves **déjà connectés une fois**. Au premier cours, l'enseignant
voit donc sa classe se remplir au fil des connexions. L'étape suivante serait l'import de l'annuaire de
l'établissement (export du GAR ou de l'ENT), pour un tableau de bord complet dès le départ.

## 5. Brancher un vrai ENT ou le GAR

Tout se fait dans la console Keycloak, royaume `neorys`, « Identity providers » :

- **GAR** : NEORYS doit d'abord être déclaré comme ressource au GAR (contrat, déclaration de la ressource et des
  attributs demandés). Le GAR propose ensuite SAML 2.0 (et des exemples OIDC et CAS dans son référentiel technique).
  Créer un fournisseur SAML avec les métadonnées du GAR, puis un mappeur « Attribute Importer » par attribut :
  `IDO` → `ent_ido`, `UAI` → `ent_uai`, `PRO` → `ent_profils`, `DIV` → `ent_classes`, `P_MAT` → `ent_matieres`,
  `CIV` → `ent_civilite`, `PRE` → `firstName`, `NOM` → `lastName`. Ne demander au GAR que ces attributs.
- **ENT en OpenID Connect ou OAuth2** : fournisseur « OpenID Connect v1.0 », sur le modèle de `ent-demo`
  (`keycloak/realm-neorys.json`), avec les mappeurs de claims correspondants.
- **ENT en CAS seulement** : Keycloak n'a pas de client CAS natif ; il faut une extension, ou passer par le GAR.

Mettre ensuite le code UAI de l'établissement dans NEORYS (table `institution`, colonne `uai`).

**Production** : Keycloak derrière HTTPS (`sslRequired` à `external` ou `all` dans les royaumes ; les fichiers de
développement le mettent à `none`), base PostgreSQL dédiée, secrets hors du dépôt, mot de passe administrateur
changé. Les fichiers `keycloak/realm-*.json` sont des modèles de développement.

## 6. Traces xAPI (`backend/app/services/xapi.py`)

Chaque trace d'apprentissage produit, **dans la même transaction**, une déclaration xAPI 1.0.3 stockée dans
`xapi_statement` :

| Trace NEORYS | Verbe | Résultat |
|---|---|---|
| Réponse à un exercice (`learning_event`) | `http://adlnet.gov/expapi/verbs/answered` | `success`, indice le plus précis reçu, erreur type, avec étapes, moteur |
| Indice demandé, niveaux 1 à 4 (`hint_request`) | `https://xapi.neorys.fr/verbs/requested-hint` | niveau, situation, difficulté visée |
| Solution affichée, niveau 5 | `https://xapi.neorys.fr/verbs/viewed-solution` | situation |

Chaque déclaration porte les **compétences en jeu** (`…/extensions/knowledge-components`, codes C1 à C6 ou du
prérequis), la séance, le cours, la version du pack et l'essai (`context.registration`). C'est exactement ce dont
un modèle BKT a besoin : une suite ordonnée « élève, compétence, réussite, aide reçue ».

**Pseudonymisation** : l'élève est `actor.account.name` = HMAC-SHA256 de son identifiant interne avec une clé
serveur (`XAPI_PSEUDONYM_KEY`, dérivée de `NEORYS_JWT_SECRET` si vide). Ni nom, ni identifiant ENT, ni identifiant
interne. Les lignes écrites par l'élève ne sont pas recopiées (`XAPI_INCLUDE_RESPONSES=false`). Garder la même clé
d'un export à l'autre, sinon les pseudonymes changent.

Identifiants déterministes (uuid5 de la trace source) : le rattrapage et l'envoi au LRS peuvent être rejoués sans
doublon.

Commandes :

```bash
python -m app.cli xapi-backfill                     # déclarations des traces qui n'en ont pas (base existante)
python -m app.cli xapi-export --out traces.jsonl    # toutes les déclarations (JSON Lines)
python -m app.cli xapi-export --format bkt --out bkt.csv
                                                    # une ligne par (réponse, compétence) : format d'entrée de pyBKT
python -m app.cli xapi-push                         # envoi au LRS externe (XAPI_LRS_URL), par lots
python -m app.cli xapi-forget <identifiant>         # droit à l'effacement d'un élève
```

Le CSV BKT (`order_id, user_id, skill_name, correct, hint_level, solution_shown, timestamp, activity`) est calculé
**uniquement à partir des déclarations xAPI** : c'est la preuve qu'elles suffisent pour entraîner le modèle. Une
réponse donnée après la solution affichée compte comme un échec ; le niveau d'indice reste disponible pour un BKT
qui modélise l'aide.

Le LRS externe (Ralph, Learning Locker…) est facultatif. L'envoi ne se fait jamais pendant une requête d'élève : un
LRS lent ou absent ne ralentit pas le tuteur.

## 7. Essayer sur la VM (sans Docker)

```bash
./scripts/keycloak-dev.sh     # 2e terminal : télécharge Keycloak 26.8.2 (une fois), configure backend/.env, lance
./scripts/dev.sh              # 1er terminal : à relancer après le premier lancement de Keycloak
```

Le script installe Java 21 si besoin, prend la première adresse IP de la VM (`KC_HOST=… ` pour en forcer une),
crée des secrets aléatoires (`backend/var/keycloak/secrets.env`), importe les royaumes `neorys` et `ent-demo`,
écrit `OIDC_*` dans `backend/.env` et relie la démo à l'ENT simulé (`python -m app.cli ent-demo-links`, sans
effacer la base). Keycloak occupe environ 0,5 à 0,7 Go de mémoire.

Comptes de l'ENT simulé (mot de passe `demo`) :

| Compte ENT | Ce qu'on vérifie |
|---|---|
| `martin` | Mme Martin retrouve sa 3e A et ses élèves |
| `tom`, `ines`, `sami` | chaque élève retrouve ses traces de démonstration |
| `lina` | nouvelle élève : compte créé, inscrite en 3e A, apparaît dans la classe de Mme Martin |
| `bernard` | nouvel enseignant de 3e B : son cours de mathématiques est créé à sa première connexion |
| `noe` | élève de 3e B : rejoint la classe de M. Bernard |
| `parent` | parent d'Inès : relié à elle, charte à accepter, puis « Mes enfants » (docs/28) |
| `direction` | profil non ouvert : refusé, avec un lien pour se déconnecter de l'ENT |

Console d'administration Keycloak : `http://<IP>:8080/admin` (admin / admin, développement uniquement).
