# NEORYS — Modèle de données initial

*Version 0.1 — décembre 2026 — statut : proposition à valider.*

Ce modèle est celui de la **plateforme**, pas seulement du PoC. Le PoC n'en utilise qu'une partie, mais chaque objet a déjà son identité et ses relations explicites, pour ne pas avoir à refondre la base après la démonstration.

## 1. Principes

1. **Objets métier de première classe.** Chaque notion, compétence, erreur type, preuve ou diagnostic est une ligne avec un identifiant, et non un fragment de JSON ou de texte généré. Le JSON est réservé aux instantanés d'audit et aux réponses brutes du LLM.
2. **Trois familles de données, trois cycles de vie.**
   - *Contenu pédagogique* (pack) : versionné, soumis à validation.
   - *Traces* (`LearningEvent`) : immuables, ajout seul.
   - *Données dérivées* (`Evidence`, `CompetencyMastery`, `Diagnostic`, `Recommendation`) : recalculables à partir des traces et des règles versionnées.
3. **Provenance et validation partout** (voir §2).
4. **Le chapitre est un pack.** Le contenu disciplinaire est rattaché à un `ChapterPack`. Le cœur ne connaît aucun chapitre.
5. **Versions figées dans les analyses.** Une preuve référence la version de la politique de maîtrise et du moteur qui l'ont produite. Une modification du référentiel n'altère jamais l'historique.

## 2. Champs communs

Tous les objets de contenu pédagogique (Concept, Competency, Prerequisite, Misconception, Intervention, Activity, Assessment) portent :

| Champ | Type | Rôle |
|---|---|---|
| `id` | UUID | Identité technique. |
| `pack_id` | UUID → ChapterPack | Pack d'appartenance. |
| `code` | texte | Identifiant stable et lisible dans le pack (`C3`, `M01`, `E10`). Unique par pack. |
| `version` | entier | Incrémenté à chaque modification ; l'ancienne version est conservée. |
| `provenance_type` | énum | `document`, `teacher`, `rule`, `ai`, `student_response`, `import`. |
| `provenance_ref` | texte | Passage source (`RES-COURS#bloc-12`), règle (`mastery_policy@1`), trace, etc. |
| `provenance_detail` | JSONB | Pour `ai` : modèle, version du prompt, identifiant de l'appel (`LlmCall`). Seul usage de JSON hors audit. |
| `validation_status` | énum | `proposed`, `validated`, `to_review`, `rejected`. |
| `created_at`, `created_by`, `updated_at` | | Traçabilité. |

L'interface affiche « Proposé par l'IA » quand `validation_status = proposed` et `provenance_type = ai`.

## 3. Les 17 objets métier

Les 15 objets de la note de cadrage, plus **Misconception** et **Evidence**, indispensables pour que le diagnostic repose sur des données et non sur du texte libre.

### 3.1 Organisation

**1. User** — utilisateur et rôle.
`id`, `institution_id`, `role` (`admin`, `teacher`, `student`), `display_name`, `email` (nullable ; jamais pour les élèves du PoC), `pseudonym`, `created_at`, `deleted_at`.

**2. Institution** — établissement.
`id`, `name`, `type` (`college`, `lycee`…), `country`, `settings`.

**3. Course** — cours et discipline pour un groupe.
`id`, `institution_id`, `discipline`, `label`, `group_id`, `teacher_id`.
Relations : `CoursePack` (cours ↔ packs utilisés, avec la version du pack), `Group` (classe) et `GroupMember`.

### 3.2 Ressources

**4. Resource** — document pédagogique importé.
`id`, `course_id`, `title`, `mime_type`, `file_uri`, `checksum`, `version`, `uploaded_by`, `uploaded_at`, `processing_status` (`pending`, `extracting`, `extracted`, `validated`, `failed`), `error_message`.
Objet auxiliaire **ResourceChunk** : `id`, `resource_id`, `order`, `kind` (`heading`, `paragraph`, `list`, `table`, `exercise`), `anchor` (`b001`…), `text`, `locator` (page, paragraphe, section), `embedding` (`vector`, pgvector). C'est la cible des `provenance_ref` de type `document` (`RES-…#b015`).
Versionnement : `lineage_id` (toutes les versions d'un même document), `original_filename`, `size_bytes`. Réimporter le même fichier ne crée rien ; un fichier de même nom au contenu différent crée la version suivante.

**ExtractionRun** *(module 2)* — `id`, `resource_id`, `llm_call_id`, `prompt_id`, `prompt_version`, `provider`, `model`, `status` (`running`, `succeeded`, `failed`), `error`, `item_count`, `requested_by`, `created_at`, `finished_at`.

**ExtractedItem** *(module 2, zone de proposition)* — `id`, `run_id`, `resource_id`, `kind` (`concept`, `definition`, `competency`, `objective`, `prerequisite`, `misconception`, `method`, `example`, `exercise`), `label`, `content`, `rationale`, `source_chunk_id`, `source_anchor`, `source_quote`, `source_start`, `source_end`, `sourced`, `match_code`, `match_method` (`ai`, `lexical`, `teacher`), `match_score`, `status` (statuts de validation), `edited`, `original` (proposition brute conservée si l'enseignant modifie), `merged_object_type`, `merged_object_id`, `merged_code`, `decided_by`, `decided_at`. N'est jamais lu par le tuteur.

**ReferentialSource** *(module 2 → module 3)* — `object_type`, `object_id`, `resource_id`, `chunk_id`, `extracted_item_id`, `quote` : relie un objet du référentiel aux passages de ressources qui le traitent.

### 3.3 Référentiel (contenu du pack)

**ChapterPack** (objet de structure) — `id`, `code` (`maths-equations-inequations-1`), `version`, `title`, `discipline`, `level`, `locale`, `domain_engine` (`algebra.linear_1var`), `validation_status`, `loaded_at`.

**5. Concept** — notion.
Champs communs + `label`, `definition`.
Relations : `ConceptRelation(from_id, to_id, type)` avec `type` ∈ `part_of`, `depends_on`, `specializes`, `extends`, `represents`, `checks`, `defined_for`, `produces`, `analogous_to`.

**6. Competency** — compétence.
Champs communs + `label`, `description`.
Relations : `CompetencyCriterion(competency_id, order, text)` ; `CompetencyConcept` ; `CompetencyRequirement(competency_id, required_id)` (graphe acyclique) ; `CompetencyPrerequisite`.

**7. Prerequisite** — prérequis d'un chapitre antérieur.
Champs communs + `label`, `description`, `external_competency_id` (nullable : pointera vers la compétence d'un autre pack quand il existera).
Relation : `PrerequisiteIndicator(prerequisite_id, text)`.

**8. Activity** — exercice ou activité.
Champs communs + `title`, `type` (`equation`, `inequation`, `identification`, `verification`, `true_false`, `problem`, `number_line`), `statement`, `math_relation`, `math_candidate`, `math_claim`, `expected_solution`, `expected_number_line_bound`, `expected_number_line_closed`, `expected_number_line_side`, `expected_boolean`, `context_answer`, `context_rule`, `role` (`practice`, `discriminating`, `remediation`, `verification`, `assessment`), `difficulty` (1–3), `input_mode` (`steps`, `final`, `form`), `engine_checked_at` (date de vérification par le moteur de domaine).
Relations : `ActivityCompetency(activity_id, competency_id, role main|secondary)` ; `ActivityDiscriminates(activity_id, misconception_id)` ; `WorkedSolutionStep(activity_id, order, line)` ; `ExpectedField(activity_id, key, value)` pour les activités d'identification.

> Les champs `math_*` et `expected_*` sont propres au moteur de domaine algébrique. Pour la géométrie, le moteur correspondant lira ses propres champs dans une table d'extension `ActivityDomainPayload(activity_id, engine, payload JSONB)`, validée par le schéma du moteur. Le cœur ne lit jamais ces champs : il ne manipule que le résultat de l'analyse (correct, rupture, erreur type).

**9. Assessment** — évaluation.
Champs communs + `course_id`, `title`, `duration_min`, `total_points`, `source_resource_id`.
Relations : **AssessmentItem** `(id, assessment_id, order, points, activity_id)` : une question réutilise la structure d'`Activity` (rôle `assessment`), ce qui permet d'analyser ses réponses avec le même moteur ; `RubricCriterion(item_id, points, text)`.

**16. Misconception** — erreur type *(ajouté)*.
Champs communs + `label`, `description`, `likely_cause`, `example_from`, `example_to`.
Relations : `MisconceptionCompetency` ; `MisconceptionDetector(misconception_id, type step_mutation|answer_signature|notation|context, rule, params)` ; `MisconceptionIntervention` ; `MisconceptionPrerequisite`.

**13. Intervention** — action pédagogique du catalogue.
Champs communs + `label`, `kind` (`explanation`, `visual_representation`, `guided_exercise`, `contrasting_examples`, `reminder`), `explanation` (texte de référence validé), `priority`, `duration_min`, `success_rule` (`all_correct`, `all_correct_with_steps`).
Relations : `InterventionTarget(intervention_id, misconception_id)` ; `InterventionActivity(intervention_id, activity_id, phase remediation|verification, order)`.

**MasteryPolicy** (objet de structure) — `pack_id`, `version`, `evidence_weights`, `window`, `rules` : copie chargée de `mastery_policy.yaml`. Référencée par chaque preuve et chaque calcul de maîtrise.

### 3.4 Apprentissage (traces et données dérivées)

**11. LearningEvent** — trace d'apprentissage, **immuable**.
`id`, `student_id`, `course_id`, `session_id`, `activity_id`, `assessment_item_id` (nullable), `recommendation_id` (nullable : la trace répond à une recommandation du tuteur), `occurred_at`, `input_mode`, `steps` (`text[]`, lignes de l'élève dans l'ordre), `final_answer`, `number_line_bound`, `number_line_closed`, `number_line_side`, `context_answer`, `boolean_answer`, `form_answer` (JSONB, saisie brute), `client_meta`.
Objet auxiliaire **ResponseAnalysis** (dérivé) : `event_id`, `engine` + `engine_version`, `correct`, `core_correct`, `rupture_line`, `misconception_id`, `detector_type`, `line_results` (`bool[]`), `analyzed_at`. Plusieurs analyses peuvent exister pour un même événement (re-analyse après une nouvelle version du moteur) ; la plus récente fait foi.
Objet auxiliaire **LearningSession** : `id`, `course_id`, `label`, `date`.

**17. Evidence** — preuve *(ajouté)*.
`id`, `student_id`, `event_id`, `analysis_id`, `competency_id`, `polarity` (+1 / −1), `weight` (décimal), `kind` (`final_answer_only_correct`, `steps_correct`, `discriminating_correct`, `verification_correct`, `misconception_detected`, `unclassified_error`, `final_answer_only_wrong`, `teacher_observation`), `misconception_id` (nullable), `policy_version`, `provenance_type` (`rule` en général ; `teacher` pour une observation saisie ; `ai` pour une hypothèse IA de confiance faible), `created_at`.

**10. StudentProfile** — profil apprenant (dérivé, recalculable).
`id`, `student_id`, `course_id`, `pack_id`, `policy_version`, `computed_at`.
Relation : **CompetencyMastery** `(profile_id, competency_id, state not_observed|fragile|in_progress|mastered, positive_weight, evidence_count, last_evidence_at, explanation)`. `CompetencyMasteryHistory` conserve l'état après chaque séance pour tracer l'évolution.

**12. Diagnostic** — hypothèse sur une difficulté.
`id`, `student_id`, `misconception_id` (nullable si hypothèse IA « autre »), `free_label` (si « autre »), `status` (`open`, `confirmed`, `rejected`, `resolving`, `resolved`, `escalated`), `confidence` (`low`, `medium`, `high`), `opened_at`, `opened_in_session`, `resolving_since`, `closed_at`, `provenance_type`, `teacher_note`.
Relations : `DiagnosticEvidence(diagnostic_id, evidence_id ou event_id, stance supports|contradicts)` ; `DiagnosticTransition(diagnostic_id, from_status, to_status, at, rule_id, event_id)` pour l'historique.

**14. Recommendation** — décision du tuteur.
`id`, `student_id`, `diagnostic_id`, `action` (`discriminating_activity`, `intervention`, `escalate_to_teacher`, `ask_teacher`), `intervention_id`, `activity_id`, `policy_rule` (ex. `tutor_policy#2`), `rationale` (texte produit par les règles), `status` (`proposed`, `approved`, `presented`, `completed`, `failed`, `dismissed`), `outcome`, `decided_by` (`rule` ou enseignant), `created_at`, `completed_at`.
Une intervention appliquée à un élève est une `Recommendation` d'action `intervention` ; son résultat (`completed` ou `failed`) découle des traces de vérification.

**15. Validation** — décision humaine.
`id`, `object_type`, `object_id`, `object_version`, `decision` (`validate`, `modify`, `reject`, `to_review`), `actor_id`, `at`, `comment`, `before` (JSONB), `after` (JSONB).
Toute modification de `validation_status` passe par une `Validation`.

### 3.5 Exploitation

**AuditLog** — `id`, `actor`, `action`, `object_type`, `object_id`, `at`, `details`. Journal des décisions automatiques et humaines.
**LlmCall** — `id`, `provider`, `model`, `prompt_id`, `prompt_version`, `input_hash`, `output` (JSONB), `schema_valid`, `latency_ms`, `cost`, `at`. Référencé par `provenance_detail` de tout objet proposé par l'IA.

## 4. Schéma des relations principales

```mermaid
erDiagram
    Institution ||--o{ User : emploie
    Institution ||--o{ Course : propose
    Course }o--o{ ChapterPack : utilise
    Course ||--o{ Resource : contient
    Resource ||--o{ ResourceChunk : "découpée en"

    ChapterPack ||--o{ Concept : contient
    ChapterPack ||--o{ Competency : contient
    ChapterPack ||--o{ Prerequisite : contient
    ChapterPack ||--o{ Misconception : contient
    ChapterPack ||--o{ Intervention : contient
    ChapterPack ||--o{ Activity : contient
    ChapterPack ||--|| MasteryPolicy : "régie par"

    Competency }o--o{ Concept : mobilise
    Competency }o--o{ Competency : requiert
    Competency }o--o{ Prerequisite : "a pour prérequis"
    Misconception }o--o{ Competency : affecte
    Misconception }o--o{ Intervention : "traitée par"
    Activity }o--o{ Competency : "observe"
    Activity }o--o{ Misconception : discrimine
    Intervention }o--o{ Activity : "remédiation / vérification"
    Assessment ||--o{ AssessmentItem : comporte
    AssessmentItem }o--|| Activity : "réutilise"

    User ||--o{ LearningEvent : produit
    LearningEvent }o--|| Activity : "répond à"
    LearningEvent ||--o{ ResponseAnalysis : "analysée par"
    LearningEvent ||--o{ Evidence : "génère"
    Evidence }o--|| Competency : concerne
    Evidence }o--o| Misconception : "révèle"
    User ||--o{ StudentProfile : possède
    StudentProfile ||--o{ CompetencyMastery : "état par compétence"
    User ||--o{ Diagnostic : concerne
    Diagnostic }o--|| Misconception : "hypothèse sur"
    Diagnostic }o--o{ Evidence : "justifié par"
    Diagnostic ||--o{ Recommendation : "déclenche"
    Recommendation }o--o| Intervention : applique
    Recommendation }o--o| Activity : propose
    Validation }o--|| User : "décidée par"
```

## 5. Du pack aux tables

Le chargeur de pack (`pack loader`) lit les fichiers YAML de `data/packs/<pack>/` et crée ou met à jour les objets :

| Fichier du pack | Objets créés |
|---|---|
| `pack.yaml` | ChapterPack |
| `concepts.yaml` | Concept, ConceptRelation |
| `prerequisites.yaml` | Prerequisite, PrerequisiteIndicator |
| `competencies.yaml` | Competency, CompetencyCriterion, CompetencyConcept, CompetencyRequirement, CompetencyPrerequisite |
| `misconceptions.yaml` | Misconception, MisconceptionCompetency, MisconceptionDetector, MisconceptionIntervention |
| `interventions.yaml` | Intervention, InterventionTarget, InterventionActivity |
| `activities.yaml` | Activity, ActivityCompetency, ActivityDiscriminates, WorkedSolutionStep, ExpectedField |
| `assessments.yaml` | Assessment, AssessmentItem (+ Activity de rôle `assessment`), RubricCriterion |
| `mastery_policy.yaml` | MasteryPolicy |
| `course.md` | Resource de référence (+ ResourceChunk) |

Un objet créé par la validation d'un élément extrait porte `provenance_detail.origin = "resource_extraction"` : le rechargement du pack ne le fait pas passer à `to_review`.

Règles du chargeur : le `code` est la clé de rapprochement ; un objet dont le contenu change reçoit une nouvelle version ; un objet absent du nouveau pack passe à `to_review` (jamais supprimé) ; le pack est rejeté en bloc si `tools/validate_pack.py` échoue.

## 6. Ce qui rend le modèle extensible

- **Nouveau chapitre de mathématiques** (fonctions affines, systèmes) : nouveau pack, même moteur algébrique enrichi de nouvelles transformations fautives. Aucune table ne change.
- **Géométrie ou physique** : nouveau pack + nouveau moteur de domaine qui implémente la même interface (`check_answer`, `check_step`, `detect_misconceptions`) et ses propres données dans `ActivityDomainPayload`. Evidence, Diagnostic, maîtrise, tuteur et tableaux de bord restent identiques, car ils ne consomment que le résultat de l'analyse.
- **Prérequis inter-chapitres** : `Prerequisite.external_competency_id` relie deux packs ; le graphe de compétences devient global.
- **Intégration Moodle** : les traces Moodle deviennent des `LearningEvent` (provenance `import`), sans changer le reste.
- **Modèle IA local** : seul le fournisseur derrière `LlmCall` change.

## 7. Points ouverts

- Faut-il un objet `Skill` plus fin que `Competency` (sous-compétences) ? Non nécessaire pour le PoC ; les critères observables en tiennent lieu.
- Granularité des versions : version par objet (proposé ici) ou version par pack seulement. La version par objet est plus lourde mais indispensable à la validation unitaire.
- Multi-tenant : une base par établissement ou une colonne `institution_id` partout. Proposé : colonne + politiques de sécurité au niveau des lignes (RLS PostgreSQL), à décider avant la phase 3.
