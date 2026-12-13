import type { MasteryState } from "./api";

export const MASTERY: Record<MasteryState, { label: string; cls: string; dot: string }> = {
  not_observed: { label: "Non observée", cls: "bg-slate-100 text-slate-500 ring-slate-200", dot: "bg-slate-300" },
  fragile: { label: "Fragile", cls: "bg-rose-50 text-rose-700 ring-rose-200", dot: "bg-rose-500" },
  in_progress: { label: "En cours", cls: "bg-amber-50 text-amber-800 ring-amber-200", dot: "bg-amber-400" },
  mastered: { label: "Maîtrisée", cls: "bg-emerald-50 text-emerald-700 ring-emerald-200", dot: "bg-emerald-500" },
};

export const MASTERY_ORDER: MasteryState[] = ["mastered", "in_progress", "fragile", "not_observed"];

export const DIAG_STATUS: Record<string, { label: string; cls: string }> = {
  open: { label: "Hypothèse ouverte", cls: "bg-amber-50 text-amber-800 ring-amber-200" },
  confirmed: { label: "Confirmée", cls: "bg-rose-50 text-rose-700 ring-rose-200" },
  rejected: { label: "Écartée", cls: "bg-slate-100 text-slate-600 ring-slate-200" },
  resolving: { label: "En résolution", cls: "bg-sky-50 text-sky-700 ring-sky-200" },
  resolved: { label: "Résolue", cls: "bg-emerald-50 text-emerald-700 ring-emerald-200" },
  escalated: { label: "Signalée à l'enseignant", cls: "bg-violet-50 text-violet-700 ring-violet-200" },
};

export const CONFIDENCE: Record<string, string> = { low: "basse", medium: "moyenne", high: "haute" };

export const ACTION: Record<string, string> = {
  discriminating_activity: "Question discriminante",
  intervention: "Intervention",
  escalate_to_teacher: "Signaler à l'enseignant",
  ask_teacher: "Avis de l'enseignant",
};

export const RECO_STATUS: Record<string, string> = {
  proposed: "proposée",
  approved: "approuvée",
  presented: "en cours",
  completed: "terminée",
  failed: "échec",
  dismissed: "abandonnée",
};

export const EVIDENCE_KIND: Record<string, string> = {
  final_answer_only_correct: "Bonne réponse sans étapes",
  steps_correct: "Étapes correctes",
  discriminating_correct: "Question discriminante réussie",
  verification_correct: "Vérification réussie",
  misconception_detected: "Erreur type reconnue",
  unclassified_error: "Erreur non reconnue",
  final_answer_only_wrong: "Mauvaise réponse sans étapes",
  teacher_observation: "Observation de l'enseignant",
};

export const ROLE: Record<string, string> = {
  practice: "entraînement",
  discriminating: "discriminante",
  remediation: "remédiation",
  verification: "vérification",
  assessment: "évaluation",
};

export const VALIDATION: Record<string, { label: string; cls: string }> = {
  proposed: { label: "Proposé", cls: "bg-amber-50 text-amber-800 ring-amber-200" },
  validated: { label: "Validé", cls: "bg-emerald-50 text-emerald-700 ring-emerald-200" },
  to_review: { label: "À réviser", cls: "bg-orange-50 text-orange-700 ring-orange-200" },
  rejected: { label: "Rejeté", cls: "bg-slate-100 text-slate-500 ring-slate-200" },
};

export const DETECTOR: Record<string, string> = {
  step_mutation: "transformation fautive reconnue à une étape",
  answer_signature: "signature de la réponse finale",
  notation: "contrôle de la représentation",
  context: "contrôle de cohérence avec l'énoncé",
};

/** Affiche une ligne SymPy de façon lisible pour un collégien : 3*x -> 3x, <= -> ⩽. */
export function pretty(expr: string): string {
  return expr
    .replace(/(\d)\s*\*\s*x/g, "$1x")
    .replace(/\*/g, " × ")
    .replace(/<=/g, "⩽")
    .replace(/>=/g, "⩾")
    .replace(/(?<![a-z])-(?=\S)/g, "−")
    .replace(/\s+/g, " ")
    .trim();
}

export const RESOURCE_STATUS: Record<string, { label: string; cls: string }> = {
  pending: { label: "En attente", cls: "bg-slate-100 text-slate-600 ring-slate-200" },
  extracting: { label: "Extraction en cours", cls: "bg-sky-50 text-sky-700 ring-sky-200" },
  extracted: { label: "Extrait, à valider", cls: "bg-amber-50 text-amber-800 ring-amber-200" },
  validated: { label: "Validé", cls: "bg-emerald-50 text-emerald-700 ring-emerald-200" },
  failed: { label: "Échec", cls: "bg-rose-50 text-rose-700 ring-rose-200" },
};

export const EXTRACTION_KIND: Record<string, string> = {
  objective: "Objectif",
  competency: "Compétence",
  prerequisite: "Prérequis",
  definition: "Définition",
  concept: "Notion",
  misconception: "Erreur type",
  method: "Méthode",
  example: "Exemple",
  exercise: "Exercice",
};

export const EXTRACTION_KIND_PLURAL: Record<string, string> = {
  objective: "Objectifs",
  competency: "Compétences",
  prerequisite: "Prérequis",
  definition: "Définitions",
  concept: "Notions",
  misconception: "Erreurs types",
  method: "Méthodes",
  example: "Exemples",
  exercise: "Exercices",
};

export const EXTRACTION_KIND_ORDER = [
  "objective",
  "competency",
  "prerequisite",
  "definition",
  "concept",
  "misconception",
  "method",
  "example",
  "exercise",
];

export const TABLE_LABEL: Record<string, string> = {
  competency: "compétence",
  concept: "notion",
  prerequisite: "prérequis",
  misconception: "erreur type",
};
