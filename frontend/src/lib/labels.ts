import { t } from "../i18n";
import type { MasteryState } from "./api";

/** Table de libellés traduits : `MAP[code]` lit la traduction dans la langue courante (clé « prefix.code »). */
function tmap(prefix: string, codes: string[]): Record<string, string> {
  const label = (k: string) => t(`${prefix}.${k}`);
  return new Proxy({} as Record<string, string>, {
    get: (_, k) => (typeof k === "string" && codes.includes(k) ? label(k) : undefined),
    has: (_, k) => typeof k === "string" && codes.includes(k),
    ownKeys: () => codes,
    getOwnPropertyDescriptor: (_, k) =>
      typeof k === "string" && codes.includes(k) ? { enumerable: true, configurable: true, value: label(k) } : undefined,
  });
}

export const MASTERY: Record<MasteryState, { label: string; cls: string; dot: string }> = {
  not_observed: { get label() { return t("mastery.not_observed"); }, cls: "bg-slate-100 text-slate-500 ring-slate-200", dot: "bg-slate-300" },
  fragile: { get label() { return t("mastery.fragile"); }, cls: "bg-rose-50 text-rose-700 ring-rose-200", dot: "bg-rose-500" },
  in_progress: { get label() { return t("mastery.in_progress"); }, cls: "bg-amber-50 text-amber-800 ring-amber-200", dot: "bg-amber-400" },
  mastered: { get label() { return t("mastery.mastered"); }, cls: "bg-emerald-50 text-emerald-700 ring-emerald-200", dot: "bg-emerald-500" },
};

export const MASTERY_ORDER: MasteryState[] = ["mastered", "in_progress", "fragile", "not_observed"];

export const DIAG_STATUS: Record<string, { label: string; cls: string }> = {
  open: { get label() { return t("diag.open"); }, cls: "bg-amber-50 text-amber-800 ring-amber-200" },
  confirmed: { get label() { return t("diag.confirmed"); }, cls: "bg-rose-50 text-rose-700 ring-rose-200" },
  rejected: { get label() { return t("diag.rejected"); }, cls: "bg-slate-100 text-slate-600 ring-slate-200" },
  resolving: { get label() { return t("diag.resolving"); }, cls: "bg-sky-50 text-sky-700 ring-sky-200" },
  resolved: { get label() { return t("diag.resolved"); }, cls: "bg-emerald-50 text-emerald-700 ring-emerald-200" },
  escalated: { get label() { return t("diag.escalated"); }, cls: "bg-violet-50 text-violet-700 ring-violet-200" },
};

export const CONFIDENCE: Record<string, string> = tmap("confidence", ["low", "medium", "high"]);

export const ACTION: Record<string, string> = tmap("action", ["discriminating_activity", "intervention", "escalate_to_teacher", "ask_teacher"]);

export const RECO_STATUS: Record<string, string> = tmap("reco", ["proposed", "approved", "presented", "completed", "failed", "dismissed"]);

export const EVIDENCE_KIND: Record<string, string> = tmap("evidence", ["final_answer_only_correct", "steps_correct", "discriminating_correct", "verification_correct", "misconception_detected", "unclassified_error", "final_answer_only_wrong", "teacher_observation"]);

export const ROLE: Record<string, string> = tmap("activityRole", ["practice", "discriminating", "remediation", "verification", "assessment"]);

export const VALIDATION: Record<string, { label: string; cls: string }> = {
  proposed: { get label() { return t("validation.proposed"); }, cls: "bg-amber-50 text-amber-800 ring-amber-200" },
  validated: { get label() { return t("validation.validated"); }, cls: "bg-emerald-50 text-emerald-700 ring-emerald-200" },
  to_review: { get label() { return t("validation.to_review"); }, cls: "bg-orange-50 text-orange-700 ring-orange-200" },
  rejected: { get label() { return t("validation.rejected"); }, cls: "bg-slate-100 text-slate-500 ring-slate-200" },
};

export const DETECTOR: Record<string, string> = tmap("detector", ["step_mutation", "answer_signature", "notation", "context"]);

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
  pending: { get label() { return t("resourceStatus.pending"); }, cls: "bg-slate-100 text-slate-600 ring-slate-200" },
  extracting: { get label() { return t("resourceStatus.extracting"); }, cls: "bg-sky-50 text-sky-700 ring-sky-200" },
  extracted: { get label() { return t("resourceStatus.extracted"); }, cls: "bg-amber-50 text-amber-800 ring-amber-200" },
  validated: { get label() { return t("resourceStatus.validated"); }, cls: "bg-emerald-50 text-emerald-700 ring-emerald-200" },
  failed: { get label() { return t("resourceStatus.failed"); }, cls: "bg-rose-50 text-rose-700 ring-rose-200" },
};

export const EXTRACTION_KIND: Record<string, string> = tmap("kind", ["objective", "competency", "prerequisite", "definition", "concept", "misconception", "method", "example", "exercise"]);

export const EXTRACTION_KIND_PLURAL: Record<string, string> = tmap("kinds", ["objective", "competency", "prerequisite", "definition", "concept", "misconception", "method", "example", "exercise"]);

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

export const TABLE_LABEL: Record<string, string> = tmap("table", ["competency", "concept", "prerequisite", "misconception"]);
