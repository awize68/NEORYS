// « M'exercer » sans réseau : correction provisoire par le moteur léger, indices des échelles préparées, réponse
// mise en file d'envoi. Mêmes formes de données que les réponses du serveur, pour que l'écran ne change pas.

import type { LineCheck } from "../lib/api";
import { t } from "../i18n";
import { LIGHT_ENGINE, lightCheck, type LightVerdict, type LightWork } from "./light";
import type { OfflineActivity } from "./sync";

export function lightVerdict(act: OfflineActivity, work: LightWork): LightVerdict {
  if (!act.check) return { status: "unknown", misconception: null, missing: null };
  return lightCheck(act.check, work, { number_line: act.has_number_line, context: act.has_context });
}

/** Vérification provisoire : seule la dernière ligne est jugée, les autres le seront au retour du réseau. */
export function lightLineCheck(act: OfflineActivity, work: LightWork): LineCheck & { offline: true } {
  const v = lightVerdict(act, work);
  const last = work.steps.length - 1;
  if (!act.check) {
    // Exercice que le moteur léger ne sait pas corriger (construction...) : correction au retour du réseau.
    return {
      lines: work.steps.map((text) => ({ text, status: "unchecked" as const })), situation: "stuck", solved: false,
      correct: false, message: t("offline.check.deferred"), hint_available: true,
      progress: { ok: 0, total: 0, text: "" }, wrong_line: null, engine: LIGHT_ENGINE, offline: true,
    };
  }
  const lines = work.steps.map((text, i) => ({
    text,
    status: (i === last && v.status !== "unknown" ? (v.status === "correct" ? "ok" : "wrong") : "unchecked") as LineCheck["lines"][number]["status"],
  }));
  const situation = v.status === "correct" ? (v.missing ?? "done") : v.status === "wrong" ? "error" : "stuck";
  const message =
    v.status === "correct"
      ? t(v.missing === "number_line" ? "offline.check.numberLine" : "offline.check.correct")
      : v.status === "wrong"
        ? t(v.missing === "context" ? "offline.check.context" : "offline.check.wrong")
        : t("offline.check.unknown");
  return {
    lines, situation, solved: v.status === "correct" && !v.missing, correct: v.status === "correct", message,
    hint_available: v.status !== "correct" || !!v.missing,
    progress: { ok: v.status === "correct" ? lines.length : 0, total: lines.length, text: "" },
    wrong_line: v.status === "wrong" ? last : null, engine: LIGHT_ENGINE, offline: true,
  };
}

/** Échelle d'indices à suivre : celle de l'erreur type reconnue, sinon l'échelle générale. */
export function ladderKey(act: OfflineActivity, work: LightWork): string {
  const v = lightVerdict(act, work);
  if (v.status === "wrong") return v.misconception && act.hints[v.misconception] ? v.misconception : "error";
  return "stuck";
}
