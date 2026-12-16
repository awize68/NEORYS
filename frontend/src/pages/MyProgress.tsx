import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Card, ErrorBox, Loading, Pill } from "../components/ui";
import { api, type ChapterProgress, type MasteryState, type StudentProgress } from "../lib/api";
import { MASTERY } from "../lib/labels";
import { t } from "../i18n";

/** Libellés pour l'élève (le libellé enseignant reste dans MASTERY). */
export const STUDENT_STATE: Record<MasteryState, string> = {
  get not_observed() { return t("state.not_observed"); },
  get fragile() { return t("state.fragile"); },
  get in_progress() { return t("state.in_progress"); },
  get mastered() { return t("state.mastered"); },
};

export function StudentStatePill({ state, label }: { state: MasteryState; label?: string }) {
  return (
    <Pill cls={MASTERY[state].cls}>
      <span className={`h-1.5 w-1.5 rounded-full ${MASTERY[state].dot}`} />
      {label ?? STUDENT_STATE[state]}
    </Pill>
  );
}

const TREND = {
  up: { icon: "↗", cls: "text-emerald-600", get title() { return t("trend.up"); } },
  down: { icon: "↘", cls: "text-amber-600", get title() { return t("trend.down"); } },
  same: { icon: "→", cls: "text-slate-400", get title() { return t("trend.same"); } },
} as const;

export default function MyProgress() {
  const q = useQuery({ queryKey: ["progress", "me"], queryFn: () => api<StudentProgress>("/api/students/me/progress") });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const p = q.data!;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">{t("nav.myProgress")}</h1>
          <p className="text-sm text-slate-500">{t("progress.intro")}</p>
        </div>
        <Link to="/moi/exercices" className="text-sm text-brand-700 hover:underline">
          {t("common.forward", { label: t("progress.details") })}
        </Link>
      </div>
      {p.chapters.length === 0 && <p className="text-sm text-slate-500">{t("home.noChapter")}</p>}
      {p.chapters.map((ch) => (
        <ChapterCard key={`${ch.course.code}/${ch.chapter.code}`} ch={ch} />
      ))}
    </div>
  );
}

export function ChapterCard({ ch }: { ch: ChapterProgress }) {
  const total = ch.competencies.length || 1;
  const order: MasteryState[] = ["mastered", "in_progress", "fragile", "not_observed"];
  const sessionLabel = (code: string) => ch.sessions.find((s) => s.code === code)?.label.split("—")[0].trim() ?? code;
  return (
    <Card
      title={
        <span>
          {ch.chapter.title}
          <span className="ms-2 text-xs font-normal text-slate-400">{ch.course.label}</span>
        </span>
      }
      actions={
        <div className="flex items-center gap-2">
          <Link
            to={`/moi/chapitres/${ch.chapter.code}?cours=${ch.course.code}`}
            className="rounded-md border border-slate-200 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50"
          >
            {t("progress.summary")}
          </Link>
          <Link to="/essai" className="rounded-md bg-brand-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-700">
            {t("progress.keepPractising")}
          </Link>
        </div>
      }
    >
      <p className="text-sm text-slate-700">{ch.headline}</p>
      <div className="mt-3 flex h-2.5 overflow-hidden rounded-full bg-slate-100" aria-label={t("progress.distribution")}>
        {order.map((s) =>
          ch.counts[s] ? (
            <span key={s} className={MASTERY[s].dot} style={{ width: `${(100 * ch.counts[s]) / total}%` }} title={`${STUDENT_STATE[s]} : ${ch.counts[s]}`} />
          ) : null,
        )}
      </div>
      <div className="mt-2 flex flex-wrap gap-3 text-xs text-slate-500">
        {order.map((s) => (
          <span key={s} className="inline-flex items-center gap-1">
            <span className={`h-2 w-2 rounded-full ${MASTERY[s].dot}`} />
            {STUDENT_STATE[s]} : {ch.counts[s]}
          </span>
        ))}
      </div>

      <ul className="mt-5 grid gap-3 md:grid-cols-2">
        {ch.competencies.map((c) => (
          <li key={c.code} className="rounded-lg border border-slate-200 p-3">
            <div className="flex items-start justify-between gap-3">
              <p className="text-sm font-medium text-slate-800">{c.label}</p>
              <div className="flex shrink-0 items-center gap-1">
                {c.trend && (
                  <span className={`text-base leading-none ${TREND[c.trend].cls}`} title={TREND[c.trend].title}>
                    {TREND[c.trend].icon}
                  </span>
                )}
                <StudentStatePill state={c.state} label={c.state_label} />
              </div>
            </div>
            {c.history.length > 0 && (
              <ol className="mt-3 flex items-center gap-1" aria-label={t("progress.overSessions")}>
                {c.history.map((h) => (
                  <li key={h.session} className="flex flex-1 flex-col items-center gap-1">
                    <span className={`h-2 w-full rounded-full ${MASTERY[h.state].dot}`} title={`${sessionLabel(h.session)} : ${h.label}`} />
                    <span className="text-[10px] text-slate-400">{sessionLabel(h.session).replace("Séance", t("progress.sessionShort"))}</span>
                  </li>
                ))}
              </ol>
            )}
            <p className="mt-2 text-xs text-slate-600">{c.message}</p>
          </li>
        ))}
      </ul>
    </Card>
  );
}
