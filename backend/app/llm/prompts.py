"""Registre des prompts versionnés et de leurs schémas de sortie.

Modifier le texte d'un prompt = incrémenter sa version : `llm_call` garde la trace de la version
utilisée pour chaque objet proposé par l'IA.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field


class StudentExplanation(BaseModel):
    """Reformulation, pour l'élève, de l'explication validée d'une intervention."""

    text: str = Field(min_length=1, max_length=1500)
    reading_level: str = "college"
    source_intervention: str


class HintRephrasing(BaseModel):
    """Reformulation, pour l'élève, d'un indice rédigé et validé dans le pack."""

    text: str = Field(min_length=1, max_length=800)


class SourcedExplanation(BaseModel):
    """Reformulation d'un indice validé, appuyée sur des passages du cours validé (RAG)."""

    text: str = Field(min_length=1, max_length=800)
    cited: list[str] = Field(default_factory=list)
    """Identifiants des passages utilisés (« S1 », « S2 ») : ils doivent figurer parmi ceux fournis."""


ExtractionKind = Literal["concept", "definition", "competency", "objective", "prerequisite", "misconception",
                         "method", "example", "exercise"]


class ExtractedElement(BaseModel):
    """Un élément pédagogique repéré dans un document, avec son passage source."""

    kind: ExtractionKind
    label: str = Field(min_length=1, max_length=300)
    """Intitulé court (nom de la notion, de la compétence, de la méthode...)."""
    content: str = Field(max_length=4000)
    """Texte utile : définition, description, étapes de la méthode, énoncé de l'exemple ou de l'exercice."""
    source_block: str
    """Identifiant du bloc du document d'où vient l'élément (ex. « b012 »)."""
    source_quote: str = Field(max_length=1000)
    """Citation EXACTE et courte du bloc source ; elle est vérifiée par le code (F2.4)."""
    match_code: str | None = None
    """Code d'un objet EXISTANT du référentiel qui désigne la même chose (ex. « C3 »), sinon null."""
    rationale: str = Field(default="", max_length=600)


class DocumentExtraction(BaseModel):
    elements: list[ExtractedElement]


# --------------------------------------------------------------------------- extraction ciblée (modèles locaux)
# Un petit modèle local extrait mieux quand on lui demande peu de choses à la fois : trois groupes de
# types d'éléments, chacun avec son schéma restreint, sur des morceaux du document.
FOCUS_GROUPS: dict[str, tuple[str, ...]] = {
    "referentiel": ("objective", "competency", "prerequisite"),
    "notions": ("definition", "concept"),
    # les erreurs types ont leur propre appel : mêlées aux notions, un petit modèle les oubliait (rappel 12 %)
    "erreurs": ("misconception",),
    "activites": ("method", "example", "exercise"),
}


def _focused_model(name: str, kinds: tuple[str, ...]) -> type[BaseModel]:
    from pydantic import create_model

    element = create_model(
        f"Element_{name}",
        kind=(Literal[kinds], ...),  # type: ignore[valid-type]
        label=(str, Field(min_length=1, max_length=300)),
        content=(str, Field(default="", max_length=4000)),
        source_block=(str, ...),
        source_quote=(str, Field(max_length=1000)),
        match_code=(str | None, None),
    )
    return create_model(f"Extraction_{name}", elements=(list[element], ...))


FOCUSED_MODELS: dict[str, type[BaseModel]] = {g: _focused_model(g, k) for g, k in FOCUS_GROUPS.items()}


@dataclass(frozen=True)
class Prompt:
    id: str
    version: int
    template: str
    output_model: type[BaseModel]
    offline: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    system: str | None = None
    max_output_tokens: int | None = None
    """Plafond de la réponse pour les modèles locaux (Ollama `num_predict`) : coupe une génération qui boucle."""

    def render(self, variables: dict[str, Any]) -> str:
        return self.template.format(**{k: v for k, v in variables.items() if not k.startswith("_")})


def _offline_explanation(v: dict[str, Any]) -> dict[str, Any]:
    # Hors ligne : on renvoie le texte de référence VALIDÉ du catalogue, sans reformulation.
    return {"text": v["reference_explanation"].strip(), "reading_level": "college",
            "source_intervention": v["intervention_code"]}


def _offline_sourced(v: dict[str, Any]) -> dict[str, Any]:
    # Hors ligne : le texte validé du pack, sans reformulation ni source.
    return {"text": v["hint"].strip(), "cited": []}


def _offline_hint(v: dict[str, Any]) -> dict[str, Any]:
    # Hors ligne : le texte de référence du pack, tel quel.
    return {"text": v["hint"].strip()}



# --------------------------------------------------------------------------- capsules interactives
# Brique de capsule rédigée par le LLM (docs/10-capsules-interactives.md). Le schéma est volontairement plat et
# borné : le code le convertit en brique (app/services/capsules.py), puis la vérifie (app/core/capsules.py).
class CapsuleError(BaseModel):
    code: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_]+$")
    libelle: str = Field(min_length=1, max_length=200)
    """Ce que l'élève doit surveiller, en une phrase (« faire × et ÷ avant + et − »)."""


class CapsuleChoice(BaseModel):
    nom: str = Field(max_length=40)
    dit: str = Field(max_length=200)
    correct: bool
    err: str | None = None
    explication: str = Field(max_length=400)


class CapsuleSituation(BaseModel):
    texte: str = Field(max_length=600)
    question: str = Field(max_length=200)
    choix: list[CapsuleChoice] = Field(min_length=2, max_length=3)


class CapsuleRule(BaseModel):
    titre: str = Field(max_length=120)
    texte: str = Field(max_length=300)
    exemple: str | None = Field(default=None, max_length=120)


class CapsuleOption(BaseModel):
    t: str = Field(max_length=200)
    ok: bool = False
    err: str | None = None


class CapsulePredict(BaseModel):
    q: str = Field(max_length=200)
    options: list[CapsuleOption] = Field(min_length=2, max_length=3)


class CapsuleStep(BaseModel):
    ligne: str = Field(max_length=200)
    dit: str = Field(max_length=300)
    prevoir: CapsulePredict | None = None


class CapsuleLabel(BaseModel):
    t: str = Field(max_length=100)
    case: str = Field(max_length=40)
    err: str | None = None
    pourquoi: str | None = Field(default=None, max_length=200)


class CapsuleBlank(BaseModel):
    avant: str = Field(max_length=200)
    apres: str = Field(default="", max_length=200)
    options: list[CapsuleOption] = Field(min_length=2, max_length=4)
    expl: str = Field(max_length=300)


class CapsuleActivity(BaseModel):
    geste: Literal["trier", "ordonner", "completer", "associer"]
    consigne: str = Field(max_length=200)
    err: str | None = None
    cases: list[str] = Field(default_factory=list, max_length=4)
    """trier : intitulés des cases."""
    etiquettes: list[CapsuleLabel] = Field(default_factory=list, max_length=8)
    """trier : étiquettes, chacune avec l'intitulé exact de sa case."""
    dans_l_ordre: list[str] = Field(default_factory=list, max_length=6)
    """ordonner : éléments dans le BON ordre (le lecteur les mélange)."""
    phrases: list[CapsuleBlank] = Field(default_factory=list, max_length=4)
    """completer : phrases à trou."""
    paires: list[list[str]] = Field(default_factory=list, max_length=6)
    """associer : paires [gauche, droite]."""


class CapsuleQuestion(BaseModel):
    q: str = Field(max_length=300)
    options: list[CapsuleOption] = Field(min_length=2, max_length=4)
    expl: str = Field(max_length=400)


class CapsuleDraft(BaseModel):
    """Contenu d'une capsule, rédigé à partir du cours validé."""

    titre: str = Field(max_length=80)
    objectif: str = Field(max_length=250)
    diagnostic: str = Field(max_length=400)
    erreurs: list[CapsuleError] = Field(min_length=1, max_length=6)
    situation: CapsuleSituation
    methode_titre: str = Field(max_length=100)
    regles: list[CapsuleRule] = Field(min_length=2, max_length=4)
    demonstration_sujet: str = Field(max_length=200)
    etapes: list[CapsuleStep] = Field(min_length=2, max_length=6)
    activites: list[CapsuleActivity] = Field(min_length=1, max_length=2)
    quiz: list[CapsuleQuestion] = Field(min_length=3, max_length=5)
    retenir: list[str] = Field(min_length=2, max_length=4)
    question_reformulation: str = Field(max_length=200)
    cited: list[str] = Field(default_factory=list)
    """Identifiants des passages du cours utilisés (« S1 »…) : ils doivent figurer parmi ceux fournis."""


class ExamMistake(BaseModel):
    """Erreur fréquente sur une question d'examen : la réponse fausse typique et ce qu'on dit à l'élève."""

    answer: str = Field(default="", max_length=200)
    """Réponse finale fausse typique (vide pour une question ouverte)."""
    why: str = Field(max_length=400)
    feedback: str = Field(max_length=600)


class ExamQuestionDraft(BaseModel):
    """Une question d'un sujet d'examen et son accompagnement (relu par un enseignant avant publication)."""

    number: str = Field(min_length=1, max_length=32)
    exercise: str = Field(default="", max_length=3000)
    statement: str = Field(min_length=1, max_length=3000)
    points: float | None = None
    answer_kind: Literal["value", "expression", "open"] = "open"
    expected: str | None = Field(default=None, max_length=200)
    """Réponse finale exacte (nombre ou expression), seulement pour `value` et `expression`."""
    method: str = Field(max_length=1500)
    hints: list[str] = Field(min_length=1, max_length=4)
    solution: list[str] = Field(min_length=1, max_length=12)
    mistakes: list[ExamMistake] = Field(default_factory=list, max_length=4)
    tips: list[str] = Field(default_factory=list, max_length=4)
    skills: list[str] = Field(default_factory=list, max_length=4)
    criteria: list[str] = Field(default_factory=list, max_length=6)
    """Barème détaillé (« 1 pt : formule de Pythagore citée »…), pour l'auto-évaluation de l'élève."""
    source_blocks: list[str] = Field(default_factory=list)


class ParentExplanation(BaseModel):
    """Réponse de l'IA explicative aux parents (espace Vie de classe)."""
    answer: str = Field(min_length=1, max_length=2000)
    contact_teacher: bool = False
    """Vrai si la question relève d'un échange avec l'établissement (sensible, avis sur un professeur...)."""


def _offline_parent(v: dict[str, Any]) -> dict[str, Any]:
    # Hors ligne : la réponse du guide, construite à partir des données de l'enfant, sans reformulation.
    return {"answer": v["_guide"], "contact_teacher": bool(v.get("_contact"))}


class ExamPreparation(BaseModel):
    questions: list[ExamQuestionDraft] = Field(min_length=1, max_length=60)

PROMPTS: dict[str, Prompt] = {p.id: p for p in [
    Prompt(
        id="explain_for_parent",
        version=1,
        system=("Tu aides les parents d'élèves à comprendre la scolarité de leur enfant dans NEORYS : les notes, les "
                "compétences et le travail fait avec le tuteur. Tu t'adresses à des familles qui ne connaissent pas "
                "forcément le vocabulaire de l'école, parfois dans une autre langue que celle des cours.\n"
                "Règles absolues :\n"
                "- Tu t'appuies UNIQUEMENT sur les faits fournis ; si l'information n'y est pas, tu le dis simplement "
                "et tu proposes d'interroger le professeur. Tu n'inventes ni note, ni compétence, ni date.\n"
                "- Tu n'émets aucun avis sur un professeur, une note ou une décision de l'établissement, et tu ne "
                "compares jamais l'enfant à d'autres élèves.\n"
                "- Tu ne poses aucun diagnostic (santé, comportement, trouble d'apprentissage, orientation).\n"
                "- Pour une question sensible (santé, harcèlement, conflit, sanction, désaccord avec une note), tu "
                "réponds avec bienveillance en quelques phrases et tu invites à contacter l'établissement : mets alors "
                "contact_teacher à vrai.\n"
                "- Ton ton est simple, chaleureux et encourageant, sans jargon ; vouvoie le parent.\n"
                "- 150 mots au plus, en phrases courtes ; une liste courte si elle aide."),
        template=(
            "Langue de la réponse : {language}. Réponds dans cette langue, quelle que soit celle des faits.\n\n"
            "Faits sur {child} (seule source autorisée) :\n{facts}\n\n"
            "Ce que NEORYS fait (pour expliquer) :\n{about}\n\n"
            "Question du parent : {question}\n\n"
            "Réponds en JSON conforme au schéma fourni : answer (ta réponse) et contact_teacher."
        ),
        output_model=ParentExplanation,
        offline=_offline_parent,
        max_output_tokens=1200,
    ),
    Prompt(
        id="exam_prepare",
        version=1,
        system=("Tu es professeur et correcteur d'examens nationaux. Tu prépares l'accompagnement d'un sujet "
                "officiel pour des élèves qui révisent seuls : corrigé détaillé, méthodes et astuces. Un enseignant "
                "relira tout avant publication. Tu suis le sujet fourni sans rien inventer ni omettre."),
        template=(
            "Examen : {exam} ; matière : {subject} ; niveau : {level}.\n"
            "Sujet : {title}\n\n"
            "Texte du sujet, en blocs numérotés :\n{chunks}\n\n"
            "Découpe le sujet en questions, dans l'ordre, une entrée par question numérotée de l'élève "
            "(« 1 », « 2.a », « Ex2-3 »…). Pour chacune :\n"
            "- exercise : titre et données communes de l'exercice (recopie les données utiles) ;\n"
            "- statement : l'énoncé exact de la question ; points : barème s'il est indiqué ;\n"
            "- answer_kind : `value` si la réponse finale est un nombre, `expression` si c'est une expression "
            "littérale, `open` sinon (démonstration, rédaction, justification) ; expected : la réponse finale "
            "exacte pour `value` et `expression` (sans unité), sinon null ;\n"
            "- method : la méthode générale à appliquer, sans les nombres de la question ;\n"
            "- hints : 2 à 3 indices de plus en plus précis, qui ne donnent jamais la réponse ;\n"
            "- solution : le corrigé rédigé, une étape par élément, comme on l'attend sur la copie ;\n"
            "- mistakes : les erreurs fréquentes des candidats (réponse fausse typique, pourquoi, que dire) ;\n"
            "- tips : astuces d'examen (vérification, rédaction, gestion du temps) ; skills : compétences évaluées ;\n"
            "- criteria : barème détaillé, un critère par élément avec ses points ;\n"
            "- source_blocks : identifiants des blocs du sujet utilisés.\n"
            "Tutoie l'élève. Réponds en JSON conforme au schéma fourni."
        ),
        output_model=ExamPreparation,
        max_output_tokens=16000,
    ),
    Prompt(
        id="explain_with_sources",
        version=1,
        system=("Tu es le tuteur de NEORYS pour des élèves de collège. Tu reformules un indice déjà validé par "
                "l'enseignant en t'appuyant UNIQUEMENT sur les passages du cours fournis. Tu ne résous jamais "
                "un exercice et tu ne juges jamais si un calcul est juste."),
        template=(
            "Un élève de {level} n'a pas compris l'indice suivant. Reformule-le autrement, en deux ou trois "
            "phrases courtes et bienveillantes, en tutoyant l'élève. Tu peux reprendre les mots du cours "
            "ci-dessous pour expliquer la règle.\n"
            "Règles : garde le même sens ; n'ajoute AUCUN nombre, AUCUN calcul et AUCUNE étape qui ne figure "
            "pas dans l'indice ; ne recopie pas les exemples chiffrés du cours ; ne donne jamais de solution. "
            "Dans `cited`, indique les identifiants (S1, S2…) des passages que tu as utilisés.\n"
            "Indice à reformuler :\n{hint}\n\n"
            "Passages du cours (seule source autorisée) :\n{passages}\n"
            "Réponds en JSON conforme au schéma fourni."
        ),
        output_model=SourcedExplanation,
        offline=_offline_sourced,
        max_output_tokens=500,
    ),
    Prompt(
        id="generate_capsule",
        version=1,
        system=("Tu es l'assistant pédagogique de NEORYS. Tu prépares une capsule interactive de 8 minutes pour "
                "des élèves de collège, à partir UNIQUEMENT du cours validé fourni. Un enseignant la relira avant "
                "qu'un élève la voie. Tu n'inventes aucune règle absente du cours."),
        template=(
            "Besoin visé ({target_kind}) : {target_label}\n"
            "Description : {target_description}\n"
            "Repères ou exemples du besoin : {target_examples}\n"
            "Erreurs fréquentes liées : {related_errors}\n"
            "Matière : {subject} ; niveau des élèves : {level}.\n\n"
            "Passages du cours validé (seule source autorisée) :\n{passages}\n\n"
            "Rédige la capsule en tutoyant l'élève, avec des phrases courtes, des prénoms variés et des "
            "situations de la vie quotidienne.\n"
            "1. erreurs : 2 à 4 erreurs types visées, code court en minuscules (ex. ordre_ecriture) et une phrase.\n"
            "2. situation : deux camarades ne sont pas d'accord ; un seul a raison (correct), l'autre fait "
            "l'erreur type visée (err = son code) ; une explication pour chacun.\n"
            "3. regles : 3 règles du cours, chacune avec un exemple court.\n"
            "4. etapes : la démonstration d'un exemple, une ligne par étape, avec ce qu'on dit à l'élève ; "
            "entoure de [[ ]] ce qu'on fait à cette étape ; pour 1 ou 2 étapes, une question « prevoir » avec "
            "une seule bonne option (ok).\n"
            "5. activites : 1 ou 2 gestes parmi trier (cases + etiquettes, chaque étiquette avec l'intitulé exact "
            "de sa case), ordonner (dans_l_ordre, dans le BON ordre), completer (phrases à trou) et associer "
            "(paires). Chaque piège porte le code de l'erreur visée (err).\n"
            "6. quiz : 5 questions, une seule bonne réponse (ok) ; chaque mauvaise réponse porte le code de "
            "l'erreur qu'elle révèle (err) ; une explication par question.\n"
            "7. retenir : 3 phrases ; question_reformulation : une consigne « Explique à un camarade… ».\n"
            "Tous les calculs doivent être justes : ils seront vérifiés. "
            "Dans `cited`, indique les identifiants (S1, S2…) des passages utilisés.\n"
            "Réponds en JSON conforme au schéma fourni."
        ),
        output_model=CapsuleDraft,
        max_output_tokens=6000,
    ),
    Prompt(
        id="rephrase_hint",
        version=1,
        system=("Tu es le tuteur de NEORYS pour des élèves de collège. Tu reformules un indice déjà validé par "
                "l'enseignant. Tu ne résous jamais l'exercice et tu ne juges jamais si un calcul est juste."),
        template=(
            "Un élève de {level} n'a pas compris l'indice suivant. Reformule-le autrement, en deux ou trois "
            "phrases courtes et bienveillantes, en tutoyant l'élève.\n"
            "Règles : garde exactement le même sens ; n'ajoute AUCUN nombre, AUCUN calcul et AUCUNE étape "
            "qui ne figure pas dans l'indice ; ne donne jamais la solution de l'exercice.\n"
            "Exercice de l'élève (pour le contexte seulement, ne le résous pas) : {statement}\n"
            "Indice à reformuler :\n{hint}\n"
            "Réponds en JSON conforme au schéma fourni."
        ),
        output_model=HintRephrasing,
        offline=_offline_hint,
        max_output_tokens=400,
    ),
    Prompt(
        id="explain_intervention_for_student",
        version=1,
        template=(
            "Tu aides un élève de 3e. Reformule l'explication ci-dessous avec des phrases courtes, "
            "sans changer la méthode ni ajouter de nouvelle règle.\n"
            "Erreur observée : {misconception_label}\n"
            "Explication validée par l'enseignant :\n{reference_explanation}\n"
            "Réponds en JSON conforme au schéma fourni."
        ),
        output_model=StudentExplanation,
        offline=_offline_explanation,
    ),
    Prompt(
        id="extract_course_structure",
        version=2,
        system=(
            "Tu es l'assistant d'analyse documentaire de NEORYS, plateforme d'accompagnement pédagogique. "
            "Tu aides un enseignant à structurer ses propres supports. Tu PROPOSES des éléments ; "
            "l'enseignant valide, corrige ou rejette chacun d'eux. Tu ne décides jamais de l'exactitude "
            "mathématique et tu n'inventes rien qui ne figure pas dans le document."
        ),
        template=(
            "Document : « {title} » ({level}).\n"
            "Il est découpé en blocs numérotés ; chaque bloc commence par son identifiant entre crochets.\n\n"
            "<document>\n{chunks}\n</document>\n\n"
            "Référentiel existant du chapitre (codes à réutiliser dans match_code) :\n"
            "<referentiel>\n{catalog}\n</referentiel>\n\n"
            "Repère dans le document les éléments pédagogiques suivants (champ kind) :\n"
            "- concept : une notion du chapitre (ex. inéquation, membre, solution) ;\n"
            "- definition : une définition explicitement énoncée "
            "(label = la notion définie, content = la définition) ;\n"
            "- competency : une compétence que l'élève doit acquérir, formulée par un verbe d'action ;\n"
            "- objective : un objectif annoncé par le document (« je sais... »), "
            "formulé comme une compétence ;\n"
            "- prerequisite : une connaissance d'un chapitre antérieur, supposée acquise ;\n"
            "- misconception : une erreur fréquente ou un point de vigilance signalé par le document ;\n"
            "- method : une méthode ou une procédure (content = ses étapes) ;\n"
            "- example : un exemple résolu (content = énoncé et résolution, tels qu'écrits) ;\n"
            "- exercise : un exercice proposé à l'élève (content = énoncé exact).\n\n"
            "Règles :\n"
            "1. source_block est l'identifiant du bloc d'où vient l'élément ; source_quote est une citation "
            "EXACTE, courte (une phrase au plus), copiée caractère pour caractère de ce bloc.\n"
            "2. match_code : si l'élément désigne le même objet qu'une entrée du référentiel ci-dessus "
            "(même notion, même compétence, même prérequis, même erreur type), donne son code ; sinon null. "
            "Ne force pas un rapprochement douteux : null vaut mieux qu'un faux rapprochement.\n"
            "3. Un objectif du document qui correspond à une compétence du référentiel reçoit ce code.\n"
            "4. Un même passage peut produire plusieurs éléments de kinds différents.\n"
            "5. Ne reformule pas les énoncés d'exercices ; ne résous pas les exercices.\n"
            "6. rationale : une phrase qui justifie le kind et le rapprochement.\n"
            "Réponds en JSON conforme au schéma fourni."
        ),
        output_model=DocumentExtraction,
        max_output_tokens=8192,
    ),
    *[Prompt(
        id=f"extract_focused_{group}",
        version=5,
        # Tout ce qui précède « Types demandés » est IDENTIQUE pour les trois groupes d'un morceau (et la consigne
        # et le référentiel le sont pour tous les morceaux d'un chapitre) : Ollama réutilise le calcul déjà fait
        # sur ce préfixe et ne lit que la courte fin propre au groupe.
        system="Tu analyses un cours de mathématiques de collège. Tu recopies le document, tu n'inventes rien. "
               "Tu réponds en JSON.",
        template=(
            "Consigne : lis le document, puis liste SEULEMENT les éléments des types demandés à la fin. "
            "Pour chaque élément : kind ; label (intitulé court) ; content (une phrase au plus, vide pour un "
            "exercice) ; source_block (ex. \"b012\") ; source_quote (3 à 8 mots copiés exactement du bloc) ; "
            "match_code (code ci-dessous qui désigne la même chose, sinon null). "
            "Aucun élément : {{\"elements\": []}}.\n"
            "Codes du référentiel : {catalog}\n\n"
            "Document « {title} » ({level}), en blocs [bNNN] :\n{chunks}\n\n"
            "Types demandés :\n{kinds_help}\nExemple : {example}"
        ),
        output_model=FOCUSED_MODELS[group],
        max_output_tokens=3072,
    ) for group in FOCUS_GROUPS],
]}

FOCUS_HELP = {
    "objective": ("objective = chaque objectif annoncé aux élèves (liste « objectifs », « je sais »), un élément "
                  "par ligne de la liste, avec le code de la compétence correspondante"),
    "competency": ("competency = savoir-faire GÉNÉRAL et réutilisable du chapitre : verbe à l'infinitif, SANS nombre "
                   "ni équation (ex. « Résoudre une inéquation du premier degré »). Ce n'est PAS un exercice "
                   "(« Résoudre 4x ≥ −12 »), PAS un titre (« Objectifs du chapitre »), PAS une propriété "
                   "(« Conservation du sens de l'inégalité »), PAS une étape de méthode. Donne de préférence le code "
                   "d'une compétence existante. Une compétence peut être implicite : un point de vigilance sur les "
                   "signes ou sur l'opération inverse relève de la compétence qui en parle. Une erreur à éviter "
                   "n'est PAS une compétence"),
    "prerequisite": ("prerequisite = connaissance d'une classe antérieure, supposée acquise "
                     "(« rappels », « ce qu'il faut savoir avant »)"),
    "definition": "definition = phrase qui définit un mot du cours (« Une inéquation est... »)",
    "concept": ("concept = notion, propriété ou règle du chapitre, y compris le vocabulaire (membre, terme, "
                "coefficient), les types d'objets (équation du premier degré) et les procédés (vérification par "
                "substitution) : un élément par notion, même si plusieurs sont dans le même bloc. Une erreur "
                "d'élève n'est PAS une notion"),
    "misconception": ("misconception = ERREUR d'élève que le document signale ou laisse deviner. Cherche dans "
                      "« Point de vigilance », « Attention », « Remarque », « Astuce », « Pourquoi ? », « ne pas "
                      "confondre », « il ne faut pas », « n'est qu'un raccourci », et dans les règles qui changent "
                      "un résultat (« le sens change », « non nul », « borne »). Formule l'erreur elle-même "
                      "(« Oublier de changer le sens en divisant par un négatif »), un élément par erreur, avec le "
                      "code M.. le plus proche s'il existe"),
    "method": "method = méthode ou procédure en étapes",
    "example": "example = exemple résolu dans le document",
    "exercise": "exercise = exercice ou question posé à l'élève (énoncé exact)",
}
FOCUS_EXAMPLE = {
    "referentiel": '{"elements": [{"kind": "objective", "label": "Résoudre une équation", "content": "résoudre une '
                   'équation du premier degré", "source_block": "b003", "source_quote": "résoudre une équation", '
                   '"match_code": "C3"}]}',
    "notions": '{"elements": [{"kind": "definition", "label": "Inéquation", "content": "Une inéquation est une '
               'inégalité qui contient une inconnue.", "source_block": "b031", "source_quote": "Une inéquation est", '
               '"match_code": "K09"}, {"kind": "concept", "label": "Opposé d\'un nombre", "content": "", '
               '"source_block": "b014", "source_quote": "l\'opposé de", "match_code": null}]}',
    "erreurs": '{"elements": [{"kind": "misconception", "label": "Faire passer un terme sans changer son signe", '
               '"content": "", "source_block": "b016", "source_quote": "Faire passer un terme", '
               '"match_code": "M01"}]}',
    "activites": '{"elements": [{"kind": "exercise", "label": "Résoudre 3x + 5 = 20", "content": "", '
                 '"source_block": "b046", "source_quote": "Résoudre 3x + 5 = 20", "match_code": null}]}',
}
