import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ErrorBox, Loading } from "../components/ui";
import { fmtDate, fmtNumber, t } from "../i18n";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Consent, useSelectedChild } from "./Family";

/* Relevé de notes (espace Vie de classe) : une ligne par matière, avec les notes, la moyenne de l'élève et celle de
 * la classe. Côté élève, une note sous le seuil mène au parcours de révision NEORYS et la matière mène à son dossier
 * (chapitres et exercices). Côté parent, une note sous le seuil montre l'avancement de la révision. */

interface ReportGrade {
  id: string | null; name: string; score: number | null; at: string | null; below: boolean; done: boolean;
  progress?: { done: number; total: number } | null;
}
interface ReportSubject {
  code: string; label: string; course: string; teacher: string | null; neorys: boolean; grades: ReportGrade[];
}
export interface Report {
  max: number; pass_mark: number; subjects: ReportSubject[];
  display_name?: string; groups?: string;
}

const num = (x: number | null | undefined) => (x === null || x === undefined ? "–" : fmtNumber(x, { maximumFractionDigits: 2 }));

/** Une évaluation : la note (cliquable vers NEORYS si elle est sous le seuil dans une matière NEORYS), son titre et sa date. */
function GradeItem({ g, parentOf, neorys }: { g: ReportGrade; parentOf?: string; neorys: boolean }) {
  const base = "inline-flex min-w-[3.25rem] shrink-0 items-center justify-center gap-1 rounded-md px-2 py-0.5 text-sm font-semibold tabular-nums";
  let score;
  if (g.score === null) {
    score = <span className={`${base} bg-slate-50 font-normal text-slate-400 ring-1 ring-slate-200`} title={t("releve.notGraded")}>–</span>;
  } else if (!g.below || !neorys) {
    score = <span className={`${base} ${g.below ? "bg-rose-50/60 text-rose-700" : "bg-slate-50 text-slate-800"} ring-1 ring-slate-200`}>{num(g.score)}</span>;
  } else if (g.done) {
    score = <span title={t("releve.revised")} className={`${base} bg-emerald-50 text-rose-700 ring-1 ring-emerald-300`}>{num(g.score)} <span aria-hidden className="text-emerald-700">✓</span></span>;
  } else if (parentOf) {
    const p = g.progress;
    score = (
      <Link to={`/famille/enfants/${parentOf}`} title={t("releve.parentHint")} className={`${base} bg-rose-50 text-rose-700 ring-1 ring-rose-300 hover:bg-rose-100`}>
        {num(g.score)}{p && p.total > 0 && <span className="text-xs font-normal text-violet-700">🧭 {fmtNumber(p.done)}/{fmtNumber(p.total)}</span>}
      </Link>
    );
  } else {
    score = (
      <Link to={`/moi/notes/${g.id}`} title={t("grades.rework")} className={`${base} bg-rose-50 text-rose-700 underline decoration-dotted underline-offset-2 ring-1 ring-rose-300 hover:bg-rose-100`}>
        {num(g.score)} <span aria-hidden className="text-xs">🧭</span>
      </Link>
    );
  }
  return (
    <li className="flex items-center gap-3 py-1">
      {score}
      <span className="min-w-0 flex-1 truncate text-sm text-slate-800" title={g.name}>{g.name}{g.score === null && <span className="text-slate-400"> · {t("releve.notGraded")}</span>}</span>
      {g.at && <span className="shrink-0 text-xs text-slate-400">{fmtDate(g.at)}</span>}
    </li>
  );
}

function ReportTable({ r, parentOf }: { r: Report; parentOf?: string }) {
  if (r.subjects.length === 0) return <p className="text-sm text-slate-500">{t("family.noGrades")}</p>;
  return (
    <div className="space-y-3">
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
        <div className="hidden grid-cols-[16rem_1fr] bg-brand-600 px-4 py-2 text-xs font-semibold uppercase tracking-wide text-white md:grid">
          <span>{t("releve.subject")}</span>
          <span>{t("releve.grades")}</span>
        </div>
        <ul className="divide-y divide-slate-100">
          {r.subjects.map((s) => (
            <li key={s.code} className="grid gap-2 px-4 py-3 md:grid-cols-[16rem_1fr]">
              <div>
                {parentOf ? (
                  <p className="font-semibold text-slate-900">{s.label}</p>
                ) : (
                  <Link to={s.neorys ? `/moi/dossiers/${s.code}` : `/mes-cours/${s.code}`} className="font-semibold text-brand-700 hover:underline"
                    title={t(s.neorys ? "releve.openSubject" : "releve.openCourses")}>{s.label} →</Link>
                )}
                {s.neorys && <span className="ms-2 rounded bg-violet-50 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-violet-700 ring-1 ring-violet-200">NEORYS</span>}
                {s.teacher && <p className="text-xs text-slate-500"><bdi>{s.teacher}</bdi></p>}
              </div>
              {s.grades.length === 0 ? (
                <p className="self-center text-xs text-slate-400">{t("releve.noGradeYet")}</p>
              ) : (
                <ul className="min-w-0">{s.grades.map((g, i) => <GradeItem key={g.id ?? `x${i}`} g={g} parentOf={parentOf} neorys={s.neorys} />)}</ul>
              )}
            </li>
          ))}
        </ul>
      </div>
      <ul className="space-y-1 text-xs text-slate-600">
        <li>{t("releve.scaleOnly", { max: fmtNumber(r.max), pass: fmtNumber(r.pass_mark) })}</li>
        {parentOf ? (
          <li><span className="rounded bg-rose-50 px-1 text-rose-700 ring-1 ring-rose-300">🧭</span> {t("releve.legendParent")}</li>
        ) : (
          <>
            <li><span className="rounded bg-rose-50 px-1 text-rose-700 ring-1 ring-rose-300">🧭</span> {t("releve.legendStudent")}</li>
            <li>{t("releve.legendSubject")}</li>
          </>
        )}
        <li><span className="rounded bg-violet-50 px-1 text-[10px] font-semibold text-violet-700 ring-1 ring-violet-200">NEORYS</span> {t("releve.legendNeorys")}</li>
        <li><span className="text-emerald-700">✓</span> {t("releve.legendDone")}</li>
        <li className="text-slate-400">{t("releve.notOfficial")}</li>
      </ul>
    </div>
  );
}

function StudentReport() {
  const q = useQuery({ queryKey: ["grades", "report"], queryFn: () => api<Report>("/api/grades/me/report") });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  return <ReportTable r={q.data!} />;
}

function ParentReport() {
  const qc = useQueryClient();
  const child = useSelectedChild();
  const ok = !!child && child.consent && child.receives_grades;
  const q = useQuery({ queryKey: ["parent", "report", child?.id], queryFn: () => api<Report>(`/api/parent/children/${child!.id}/report`), enabled: ok });
  if (!child) return <p className="text-sm text-slate-500">{t("family.noChild")}</p>;
  if (!child.consent) return <Consent child={child} onDone={() => qc.invalidateQueries({ queryKey: ["parent"] })} />;
  if (!child.receives_grades) return <p className="text-sm text-slate-500">{t("family.noGrades")}</p>;
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-slate-600">{t("vdc.followChild", { name: q.data!.display_name ?? child.display_name, class: q.data!.groups ?? child.groups })}</p>
        <Link to="/comprendre" className="rounded-md bg-violet-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-violet-700">💬 {t("explain.fromReport")}</Link>
      </div>
      <ReportTable r={q.data!} parentOf={child.id} />
    </>
  );
}

export function ReportPage() {
  const { user } = useAuth();
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold text-slate-900">{t("releve.title")}</h1>
      {user?.role === "parent" ? <ParentReport /> : <StudentReport />}
    </div>
  );
}
