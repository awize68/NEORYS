# 28. Capsules et connexion ENT dans la Vie de classe

Ce lot fait fonctionner les capsules (doc 10) et la connexion par l'ENT (doc 11) avec l'espace Vie de classe
(docs 22 à 27). **Moodle n'est pas modifié** : aucun fichier de l'intégration Moodle ou LTI n'a changé. Les notes
qui en viennent sont seulement lues.

## Ce qui change

### Connexion par l'ENT : les parents

- Le profil parent de l'ENT (`National_tut`) est accepté. Le parent arrive sur son accueil, puis sur « Mes enfants ».
- **Lien avec les enfants.** L'ENT transmet l'identifiant opaque (IDO) de chaque enfant, dans l'attribut
  `ent_enfants`. NEORYS relie le parent aux enfants qui ont déjà un compte dans le même établissement. Aucune autre
  donnée sur l'enfant ne transite.
- **Consentement inchangé.** L'ENT ne donne pas le consentement. À sa première visite, le parent accepte la charte,
  enfant par enfant, comme un parent invité par le Responsable (doc 22). Avant cela, il ne voit rien.
- **Minimisation.** On garde seulement le prénom et le nom du parent : pas d'e-mail, pas de téléphone, pas de mot
  de passe NEORYS. Sans e-mail, les notifications restent dans l'application. Un parent qui veut aussi des e-mails
  peut être relié par le Responsable, avec un compte classique.
- **L'ENT fait foi.** Pour un parent venu de l'ENT, un enfant retiré de sa liste dans l'ENT est délié à la connexion
  suivante. Un parent relié par le Responsable n'est jamais modifié par l'ENT.
- Un enfant qui ne s'est encore jamais connecté n'a pas de compte : il sera relié à la prochaine connexion du parent
  qui suit sa première connexion.
- Les autres profils (direction, vie scolaire, `National_dir`…) restent refusés, avec un message dans la langue du
  navigateur et un lien qui ferme aussi la session ENT.
- Un enseignant qui est aussi parent d'élève se connecte en enseignant.

### Capsules après un contrôle

- Sur la page « Ta note » (note sous le seuil, mode « après un contrôle », doc 27), une carte **« Avant de
  continuer : une capsule pour toi »** apparaît quand trois conditions sont réunies :
  1. l'élève a une erreur type **en cours** sur une compétence du parcours de lacunes ;
  2. le professeur a **validé** la capsule qui reprend cette erreur ;
  3. les garde-fous des capsules sont respectés : une capsule par jour au plus, une capsule réussie ne revient pas,
     une capsule « à reprendre » revient une seule fois, à sa date.
- La carte disparaît dès que la capsule est réussie. Le parcours de lacunes, lui, ne change pas.
- La capsule s'ouvre dans la matière de la note (`/moi/capsules/<id>?cours=<code>`), même si l'élève a plusieurs
  matières.

### Capsules dans le dossier « Cours »

- Dans une matière du dossier « Cours », la section **« Mes capsules »** liste les capsules que l'élève a déjà
  faites, avec leur verdict (acquis, presque acquis, à reprendre) et un bouton « Revoir ».
- Une capsule jamais proposée n'y apparaît pas : on ne la découvre que dans les cas utiles. Après le cours, le
  bouton « S'exercer avec le tuteur » propose déjà la capsule dans ces cas (règle `capsule#1` du recommandeur).
- Le professeur n'a rien de plus à faire : il valide les capsules dans « À valider », comme avant.

### Traces xAPI

- Les **copies d'annales rendues** (entraînement ou examen blanc, en ligne ou hors connexion) produisent une
  déclaration xAPI (verbe `completed`). Elle contient le score au rendu, puis, pour chaque question, le résultat
  (juste, faux, ouverte, sans réponse) et le niveau d'aide reçu. Les réponses écrites ne sont pas recopiées.
- `xapi-backfill` ajoute aussi ces déclarations pour les copies rendues avant la mise à jour.
- Les absences, les notes de Moodle et les notifications ne sont pas des traces d'apprentissage : elles ne partent
  pas en xAPI.

## Installation (VM Ubuntu, sans Docker)

Pas de migration ni de nouveau réglage obligatoire. Le profil parent est accepté par défaut
(`OIDC_ROLE_MAP` contient maintenant `National_tut=parent`). Si tu as défini `OIDC_ROLE_MAP` dans
`backend/.env`, ajoute-y `National_tut=parent`.

```bash
cd /opt/NEORYS
git fetch origin claude/project-thread-3ngc7h
git reset --hard origin/claude/project-thread-3ngc7h
backend/.venv/bin/pip install -r backend/requirements.txt
(cd frontend && npm ci)
cd backend
.venv/bin/alembic upgrade head
.venv/bin/python -m app.cli xapi-backfill
```

Keycloak : `./scripts/keycloak-dev.sh` réimporte maintenant les royaumes tout seul quand leurs fichiers changent
dans le dépôt. Ce lot ajoute l'attribut `ent_enfants` et deux comptes, `parent` et `direction`. Le premier
lancement après la mise à jour efface donc les comptes Keycloak de démonstration et les recrée. Les comptes NEORYS ne
sont pas touchés.

```bash
cd /opt/NEORYS && ./scripts/keycloak-dev.sh   # terminal 2 ; attendre « Listening on »
cd /opt/NEORYS && ./scripts/dev.sh            # terminal 1
```

**Vrai ENT.** Dans Keycloak, royaume `neorys`, fournisseur d'identité de l'ENT, ajouter un mappeur « Attribute
Importer » de l'attribut des enfants vers `ent_enfants`. L'attribut doit contenir les IDO des enfants, et rien
d'autre. Le GAR ne sert pas les parents : il faut passer par l'ENT ou par ÉduConnect via l'ENT.

## Tests

### Automatiques

```bash
cd /opt/NEORYS/backend
.venv/bin/python -m pytest -q tests/test_ent_xapi.py tests/test_tutor_modes.py tests/test_exams.py tests/test_capsules.py
cd ../frontend && npx tsc --noEmit && npm run build
```

- `test_ent_xapi.py` vérifie que le parent est relié aux enfants transmis par l'ENT, que les enfants inconnus sont
  ignorés, qu'aucune classe ne lui est attribuée, qu'il est délié quand l'ENT retire l'enfant, et que le
  consentement reste à donner. Il fait aussi passer une connexion ENT complète d'un parent contre un Keycloak
  simulé, et vérifie qu'un profil direction est refusé.
- `test_tutor_modes.py` : Tom (9/20) ne reçoit aucune capsule tant qu'elle n'est pas validée. Ensuite, la capsule M02
  lui est proposée après le contrôle. Un autre élève ne peut pas interroger sa note. Une fois la capsule réussie,
  elle n'est plus proposée et figure dans « Mes capsules ».
- `test_exams.py` : une copie rendue produit sa trace xAPI, sans la réponse écrite ni le nom de l'élève.

### À la main, avec la démo

Préparer les données. Ces commandes remettent la démo à zéro :

```bash
cd /opt/NEORYS/backend
.venv/bin/python -m app.cli reset-demo
.venv/bin/python -m app.cli demo-moodle --tool-url http://<IP de la VM>:5173   # notes : Tom 9/20, Inès 7/20
.venv/bin/python -m app.cli demo-capsule                                        # capsule M02 validée, Tom concerné
```

Ensuite, sur `http://<IP de la VM>:5173`, avec le bouton « Se connecter avec l'ENT » et le mot de passe `demo` :

1. **`tom`** : Relevé de notes, puis clic sur 9/20. La carte violette « Avant de continuer : une capsule pour
   toi » est au-dessus des étapes. Ouvre la capsule et va jusqu'au bout.
2. Toujours en `tom` : Cours → Mathématiques. La section « Mes capsules » montre la capsule avec son verdict, et
   « Revoir » la rouvre. Sur la page de la note, la carte a disparu si la capsule est acquise.
3. **`parent`** (Alex Fictif, parent d'Inès) : on arrive sur l'accueil. « Mes enfants » montre Inès avec la charte
   à accepter. Après « J'accepte », ses notes et son parcours sont visibles.
4. **`direction`** : message de refus et lien « Se déconnecter de l'ENT ».
5. Traces : `cd backend && .venv/bin/python -m app.cli xapi-export | grep -c completed` compte les capsules
   terminées et les copies d'annales rendues.

## Limites connues

- Un parent venu de l'ENT n'a pas d'e-mail : il ne reçoit pas les notifications par e-mail.
- Le lien parent-enfant n'est fait qu'à la connexion du parent.
- La carte capsule n'apparaît que sur une note sous le seuil qui a un parcours de lacunes.
