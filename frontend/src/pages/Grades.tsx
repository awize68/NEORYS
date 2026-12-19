import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AfterTestCapsule } from "../components/AfterTestCapsule";
import { Card, ErrorBox, Loading, Pill } from "../components/ui";
import { fmtDate, fmtNumber, t } from "../i18n";
import { api } from "../lib/api";
import type { MasteryState } from "../lib/api";
import Exercise from "./Exercise";
import { StudentStatePill } from "./MyProgress";

/** Après une note (Moodle ou examen blanc) : carte « Ta note » et parcours de remédiation avec le tuteur. */
type Grade = { id: string; source: "moodle" | "exam"; name: string; course: string | null; score: number; at: string | null; below: boolean; done: boolean; seen: boolean };
type MyGrades = { max: number; pass_mark: number; grades: Grade[] };
type StepKind = "diagnose" | "target" | "recheck" | "practice" | "check";
type Step = { kind: StepKind; activity: string; title: string; done: boolean };
type Part = { key: string; label: string; chapter: string; chapter_code: string; state: MasteryState; focus: "weak" | "contradicted"; practice_here: boolean; steps: Step[] };
type Plan = {
  id: string; name: string; course: { code: string; label: string }; score: number; max: number; pass_mark: number; below: boolean;
  at: string | null; competencies_by: "auto" | "teacher"; parts: Part[]; done: boolean; progress: { done: number; total: number };
  strengths: { key: string; label: string }[]; contradicted: boolean;
};

const STEP_CLS: Record<StepKind, string> = {
  diagnose: "bg-sky-50 text-sky-800 ring-sky-200",
  target: "bg-rose-50 text-rose-700 ring-rose-200",
  recheck: "bg-violet-50 text-violet-800 ring-violet-200",
  practice: "bg-slate-100 text-slate-700 ring-slate-200",
  check: "bg-amber-50 text-amber-800 ring-amber-200",
};

const note = (score: number, max: number) => `${fmtNumber(score)}/${fmtNumber(max)}`;

export function MyGradesCard() {
  const q = useQuery({ queryKey: ["grades", "me"], queryFn: () => api<MyGrades>("/api/grades/me"), retry: false });
  const g = q.data;
  if (!g || g.grades.length === 0) return null;
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">{t("grades.title")}</div>
      <ul className="mt-2 divide-y divide-slate-100">
        {g.grades.slice(0, 4).map((x) => (
          <li key={x.source + x.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <div className="min-w-0">
              <p className="truncate text-sm font-medium text-slate-900">{x.name}</p>
              <p className="text-xs text-slate-500">
                {x.source === "exam" ? t("grades.mock") : x.course}{x.at ? ` · ${fmtDate(x.at)}` : ""}
              </p>
            </div>
            <div className="flex items-center gap-3">
              <span className={`text-lg font-semibold ${x.below ? "text-rose-700" : "text-emerald-700"}`}>{note(x.score, g.max)}</span>
              {x.source === "exam" ? (
                <Link to={`/moi/examens/travail/${x.id}`} className="text-sm text-brand-700 hover:underline">{t("grades.review")}</Link>
              ) : x.below && !x.done ? (
                <Link to={`/moi/notes/${x.id}`} className="rounded-md bg-brand-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-700">{t("grades.rework")}</Link>
              ) : x.below ? (
                <Pill cls="bg-emerald-50 text-emerald-800 ring-emerald-200">{t("grades.reworked")}</Pill>
              ) : (
                <Link to={`/moi/notes/${x.id}`} className="text-sm text-brand-700 hover:underline">{t("grades.practice")}</Link>
              )}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function GradePlanPage() {
  const { recordId } = useParams();
  const [active, setActive] = useState<string | null>(null);
  const q = useQuery({ queryKey: ["grades", "plan", recordId], queryFn: () => api<Plan>(`/api/grades/me/${recordId}`), refetchInterval: 20000 });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const p = q.data!;
  const next = p.parts.flatMap((x) => x.steps).find((s) => !s.done);
  return (
    <div className="space-y-5">
      <Link to="/moi" className="text-sm text-brand-700 hover:underline">{t("common.backTo", { label: t("nav.myClass") })}</Link>
      <div className="rounded-xl border border-brand-100 bg-brand-50 p-5">
        <p className="text-xs font-semibold uppercase tracking-wide text-brand-700">{t("grades.yourGrade")}</p>
        <div className="mt-1 flex flex-wrap items-baseline gap-3">
          <span className={`text-3xl font-bold ${p.below ? "text-rose-700" : "text-emerald-700"}`}>{note(p.score, p.max)}</span>
          <span className="text-base font-medium text-slate-900">{p.name}</span>
        </div>
        <p className="text-sm text-slate-600">{p.course.label}{p.at ? ` · ${fmtDate(p.at)}` : ""}</p>
        <p className="mt-3"><span className="rounded-full bg-rose-50 px-2 py-0.5 text-xs font-medium text-rose-700 ring-1 ring-rose-200">{t("mode.afterTest")}</span></p>
        <p className="mt-2 text-sm text-slate-800">{p.done ? t("grades.allDone") : p.below ? t("grades.introGaps") : t("grades.introAbove")}</p>
        {p.contradicted && !p.done && <p className="mt-1 text-sm text-slate-700">{t("grades.contradicted")}</p>}
        {p.progress.total > 0 && (
          <div className="mt-3">
            <div className="h-2 overflow-hidden rounded-full bg-white">
              <div className="h-full rounded-full bg-brand-600 transition-all" style={{ width: `${(100 * p.progress.done) / p.progress.total}%` }} />
            </div>
            <p className="mt-1 text-xs text-slate-600">{t("grades.progress", { done: p.progress.done, total: p.progress.total })}</p>
          </div>
        )}
      </div>

      {p.below && !p.done && <AfterTestCapsule record={p.id} />}
      {p.parts.length === 0 && <p className="text-sm text-slate-500">{t("grades.noSkills")}</p>}
      {p.parts.map((part, i) => (
        <Card key={part.key} title={<span>{i + 1}. {part.label}</span>} actions={<StudentStatePill state={part.state} />}>
          <p className="text-xs text-slate-500">{t("grades.chapter", { chapter: part.chapter })}</p>
          <p className="mt-1 text-sm text-slate-700">{t(`grades.focus.${part.focus}`)}</p>
          {part.practice_here ? (
            <ol className="mt-3 space-y-2">
              {part.steps.map((s) => (
                <li key={s.activity} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 p-3">
                  <span className="flex items-center gap-2 text-sm">
                    <span className={s.done ? "text-emerald-600" : "text-slate-300"} aria-hidden>{s.done ? "✓" : "○"}</span>
                    <span className="font-medium text-slate-800">{s.title}</span>
                    <Pill cls={STEP_CLS[s.kind] ?? STEP_CLS.practice} title={t(`grades.stepWhy.${s.kind}`)}>{t(`grades.step.${s.kind}`)}</Pill>
                  </span>
                  <button type="button" onClick={() => setActive(active === s.activity ? null : s.activity)}
                    className={`rounded-md px-3 py-1.5 text-sm font-medium ${s.activity === next?.activity ? "bg-brand-600 text-white hover:bg-brand-700" : "border border-slate-300 text-slate-700 hover:bg-slate-50"}`}>
                    {active === s.activity ? t("grades.close") : s.done ? t("grades.again") : t("grades.start")}
                  </button>
                </li>
              ))}
            </ol>
          ) : (
            <Link to={`/moi/cours/${p.course.code}/chapitres/${part.chapter_code}`} className="mt-3 inline-block text-sm text-brand-700 hover:underline">{t("grades.openChapter")}</Link>
          )}
        </Card>
      ))}
      {p.strengths.length > 0 && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900">
          <p className="font-medium">{t("grades.strengths")}</p>
          <ul className="mt-1 list-inside list-disc">{p.strengths.map((x) => <li key={x.key}>{x.label}</li>)}</ul>
        </div>
      )}
      {active && (
        <div className="rounded-xl border-2 border-brand-100 p-2">
          <Exercise key={active} start={active} record={p.id} />
        </div>
      )}
    </div>
  );
}

/** Côté prof : contrôles lus dans Moodle, compétences repérées par NEORYS (corrigeables) et suivi des élèves. */
type Items = {
  max: number; pass_mark: number;
  items: { id: string; name: string; competencies: string[]; source: "auto" | "teacher"; count: number; average: number | null; below: number; messaged: number; started: number; done: number }[];
  competencies: { key: string; label: string; chapter: string }[];
};

export function CourseGradesCard({ courseCode }: { courseCode: string }) {
  const qc = useQueryClient();
  const key = ["grades", "course", courseCode];
  const q = useQuery({ queryKey: key, queryFn: () => api<Items>(`/api/grades/courses/${courseCode}`), retry: false });
  const [editing, setEditing] = useState<string | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const save = useMutation({
    mutationFn: ({ id, competencies }: { id: string; competencies: string[] | null }) =>
      api<Items>(`/api/grades/items/${id}`, { method: "PATCH", body: JSON.stringify({ competencies }) }),
    onSuccess: (d) => { qc.setQueryData(key, d); setEditing(null); },
  });
  const r = q.data;
  if (!r || r.items.length === 0) return null;
  const label = (k: string) => r.competencies.find((c) => c.key === k)?.label ?? k;
  return (
    <Card title={t("grades.teacher.title")}>
      <p className="mb-3 text-xs text-slate-500">{t("grades.teacher.intro", { pass: fmtNumber(r.pass_mark), max: fmtNumber(r.max) })}</p>
      <ul className="space-y-3">
        {r.items.map((it) => (
          <li key={it.id} className="rounded-lg border border-slate-200 p-3">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <span className="font-medium text-slate-900">{it.name}</span>
              <span className="text-xs text-slate-500">
                {t("grades.teacher.average", { avg: it.average === null ? "—" : note(it.average, r.max), n: it.count })}
              </span>
            </div>
            {it.below > 0 && (
              <p className="mt-1 text-sm text-slate-700">{t("grades.teacher.follow", { below: it.below, messaged: it.messaged, started: it.started, done: it.done })}</p>
            )}
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-slate-500">{it.source === "auto" ? t("grades.teacher.auto") : t("grades.teacher.byTeacher")}</span>
              {it.competencies.length === 0 && <span className="text-xs text-slate-400">—</span>}
              {it.competencies.map((c) => <Pill key={c}>{label(c)}</Pill>)}
              {editing !== it.id && (
                <button type="button" className="text-xs text-brand-700 hover:underline" onClick={() => { setEditing(it.id); setPicked(it.competencies); }}>
                  {t("grades.teacher.edit")}
                </button>
              )}
            </div>
            {editing === it.id && (
              <div className="mt-2 space-y-1 rounded-md bg-slate-50 p-3">
                {r.competencies.map((c) => (
                  <label key={c.key} className="flex items-start gap-2 text-sm">
                    <input type="checkbox" className="mt-1" checked={picked.includes(c.key)}
                      onChange={(e) => setPicked(e.target.checked ? [...picked, c.key] : picked.filter((x) => x !== c.key))} />
                    <span>{c.label} <span className="text-xs text-slate-400">· {c.chapter}</span></span>
                  </label>
                ))}
                <div className="flex flex-wrap gap-2 pt-2">
                  <button type="button" disabled={picked.length === 0 || picked.length > 3 || save.isPending}
                    className="rounded-md bg-brand-600 px-3 py-1 text-sm text-white disabled:opacity-50" onClick={() => save.mutate({ id: it.id, competencies: picked })}>
                    {t("common.save")}
                  </button>
                  <button type="button" className="rounded-md border border-slate-300 px-3 py-1 text-sm" onClick={() => save.mutate({ id: it.id, competencies: null })}>
                    {t("grades.teacher.letNeorys")}
                  </button>
                  <button type="button" className="px-2 py-1 text-sm text-slate-600" onClick={() => setEditing(null)}>{t("common.cancel")}</button>
                </div>
                {save.error && <p className="text-sm text-rose-700">{(save.error as Error).message}</p>}
              </div>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}
