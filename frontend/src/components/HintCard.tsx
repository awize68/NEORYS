import { Link } from "react-router-dom";
import type { HintOut } from "../lib/api";
import { pretty } from "../lib/labels";
import { Example } from "../pages/ChapterSummaryPage";
import { Tag } from "./ui";
import { t } from "../i18n";

// Couleur de l'étiquette selon la précision de l'indice (1 relance … 4 exemple semblable).
const LEVEL_CLS: Record<number, string> = {
  0: "bg-slate-100 text-slate-700",
  1: "bg-sky-100 text-sky-800",
  2: "bg-indigo-100 text-indigo-800",
  3: "bg-violet-100 text-violet-800",
  4: "bg-amber-100 text-amber-900",
};
const REL: Record<string, string> = { "=": "=", "<": "<", ">": ">", "<=": "⩽", ">=": "⩾" };

/** Un indice du tuteur : texte du pack (niveaux 1 et 3), contrôle calculé par SymPy (2), exemple semblable (4). */
export function HintCard({ h, rephrased, onRephrase, rephrasing }: {
  h: HintOut;
  rephrased?: { text: string; ai: boolean; reason?: string; validated?: boolean } | null;
  onRephrase?: () => void;
  rephrasing?: boolean;
}) {
  const cc = h.details.counter_check;
  const method = h.details.method;
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3 text-sm">
      <div className="mb-1 flex items-center gap-2">
        <span className={`rounded px-2 py-0.5 text-xs font-medium ${LEVEL_CLS[h.level] ?? LEVEL_CLS[0]}`}>
          {h.level > 0 ? t("hint.level", { level: h.level, max: h.max_level, label: h.level_label }) : h.level_label}
        </span>
        {h.level === 2 && <span className="text-xs text-slate-400">{t(h.details && "figure_step" in h.details ? "fig.computed" : "hint.sympy")}</span>}
      </div>
      <p dir="auto" className="whitespace-pre-line text-slate-800">{rephrased?.ai ? rephrased.text : h.text}</p>
      {rephrased?.ai && (
        <p className="mt-1 flex items-center gap-2 text-xs text-slate-500">
          <Tag kind="ai" /> {t("hint.rephrased")}{rephrased.validated ? t("hint.reviewed") : ""}{t("hint.original", { text: h.text })}
        </p>
      )}
      {rephrased && !rephrased.ai && rephrased.reason && <p className="mt-1 text-xs text-slate-500">{rephrased.reason}</p>}
      {cc && (
        <ul className="mt-2 space-y-1 rounded bg-slate-50 p-2 font-mono text-xs">
          {[...cc.lines].reverse().map((l, i) => (
            <li key={i} className={l.holds ? "text-emerald-700" : "text-rose-700"}>
              {pretty(l.text)} avec x = {pretty(cc.value)} : {pretty(l.left)} {REL[l.op] ?? l.op} {pretty(l.right)} {l.holds ? "✓ vrai" : "✗ faux"}
            </li>
          ))}
        </ul>
      )}
      {method?.pack && (
        <Link
          to={`/moi/chapitres/${method.pack}${method.course ? `?cours=${method.course}` : ""}#${method.code}`}
          className="mt-2 inline-block text-xs text-brand-700 hover:underline"
          target="_blank"
        >
          {t("hint.methodLink", { label: method.label })}
        </Link>
      )}
      {method && !method.pack && <p className="mt-2 text-xs text-slate-500">{t("hint.method", { label: method.label })}</p>}
      {h.details.sources && h.details.sources.length > 0 && (
        <details className="mt-2 text-xs">
          <summary className="cursor-pointer text-brand-700 hover:underline">
            {t("hint.seeLesson", { sources: h.details.sources.map((s) => `§ ${s.title}`).join(" · ") })}
          </summary>
          {h.details.sources.map((s) => (
            <blockquote key={`${s.resource}#${s.anchor}`} className="mt-1 border-s-2 border-slate-200 ps-2 text-slate-600">
              <p className="font-medium text-slate-700">{s.title}</p>
              <p className="whitespace-pre-line">{s.text}</p>
              <p className="mt-0.5 text-[11px] text-slate-400">{s.resource_title}</p>
            </blockquote>
          ))}
        </details>
      )}
      {h.details.example && (
        <div className="mt-2">
          <Example ex={h.details.example} />
        </div>
      )}
      {onRephrase && h.id && h.level >= 1 && h.level <= 3 && !rephrased && (
        <button type="button" disabled={rephrasing} onClick={onRephrase} className="mt-2 text-xs text-brand-700 hover:underline disabled:text-slate-400">
          {rephrasing ? t("hint.rephrasing") : t("hint.rephrase")}
        </button>
      )}
    </div>
  );
}
