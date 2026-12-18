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
  id: string; name: string; score: number; at: string | null; below: boolean; done: boolean; class_average: number | null;
  progress?: { done: number; total: number } | null;
}
interface ReportSubject {
  code: string; label: string; course: string; teacher: string | null; neorys: boolean; average: number | null; class_average: number | null;
  grades: ReportGrade[];
}
export interface Report {
  max: number; pass_mark: number; class_average: boolean; average: number | null; subjects: ReportSubject[];
  display_name?: string; groups?: string;
}

const num = (x: number | null | undefined) => (x === null || x === undefined ? "–" : fmtNumber(x, { maximumFractionDigits: 2 }));

function GradeChip({ g, parentOf, neorys }: { g: ReportGrade; parentOf?: string; neorys: boolean }) {
  const tip = `${g.name}${g.at ? ` · ${fmtDate(g.at)}` : ""}${g.class_average !== null ? ` · ${t("releve.classAvgShort")} ${num(g.class_average)}` : ""}`;
  const base = "inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-sm font-semibold tabular-nums";
  if (!g.below || !neorys) return <span title={tip} className={`${base} ${g.below ? "bg-rose-50/60 text-rose-700" : "bg-slate-50 text-slate-800"} ring-1 ring-slate-200`}>{num(g.score)}</span>;
  if (g.done) {
    return <span title={`${tip} · ${t("releve.revised")}`} className={`${base} bg-emerald-50 text-rose-700 ring-1 ring-emerald-300`}>{num(g.score)} <span aria-hidden className="text-emerald-700">✓</span></span>;
  }
  if (parentOf) {
    const p = g.progress;
    return (
      <Link to={`/famille/enfants/${parentOf}`} title={`${tip} · ${t("releve.parentHint")}`} className={`${base} bg-rose-50 text-rose-700 ring-1 ring-rose-300 hover:bg-rose-100`}>
        {num(g.score)}{p && p.total > 0 && <span className="text-xs font-normal text-violet-700">🧭 {fmtNumber(p.done)}/{fmtNumber(p.total)}</span>}
      </Link>
    );
  }
  return (
    <Link to={`/moi/notes/${g.id}`} title={`${tip} · ${t("grades.rework")}`} className={`${base} bg-rose-50 text-rose-700 underline decoration-dotted underline-offset-2 ring-1 ring-rose-300 hover:bg-rose-100`}>
      {num(g.score)} <span aria-hidden className="text-xs">🧭</span>
    </Link>
  );
}

function ReportTable({ r, parentOf }: { r: Report; parentOf?: string }) {
  const avgCls = (x: number | null) => (x === null ? "text-slate-400" : x < r.pass_mark ? "text-rose-700" : "text-slate-900");
  if (r.subjects.length === 0) return <p className="text-sm text-slate-500">{t("family.noGrades")}</p>;
  return (
    <div className="space-y-3">
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
        <table className="w-full text-sm">
          <thead className="bg-brand-600 text-start text-xs font-semibold uppercase tracking-wide text-white">
            <tr>
              <th className="px-4 py-2 text-start">{t("releve.subject")}</th>
              <th className="w-24 px-2 py-2 text-center">{t("releve.average")}</th>
              {r.class_average && <th className="hidden w-24 px-2 py-2 text-center sm:table-cell">{t("releve.classAverage")}</th>}
              <th className="hidden px-4 py-2 text-start md:table-cell">{t("releve.grades")}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {r.subjects.map((s) => (
              <tr key={s.code} className="align-top">
                <td className="px-4 py-3">
                  {parentOf ? (
                    <p className="font-semibold text-slate-900">{s.label}</p>
                  ) : (
                    <Link to={s.neorys ? `/moi/dossiers/${s.code}` : `/mes-cours/${s.code}`} className="font-semibold text-brand-700 hover:underline"
                      title={t(s.neorys ? "releve.openSubject" : "releve.openCourses")}>{s.label} →</Link>
                  )}
                  {s.neorys && <span className="ms-2 rounded bg-violet-50 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-violet-700 ring-1 ring-violet-200">NEORYS</span>}
                  {s.teacher && <p className="text-xs text-slate-500"><bdi>{s.teacher}</bdi></p>}
                  {/* Sur téléphone, les notes passent sous la matière. */}
                  <div className="mt-2 flex flex-wrap gap-1.5 md:hidden">
                    {s.grades.map((g) => <GradeChip key={g.id} g={g} parentOf={parentOf} neorys={s.neorys} />)}
                  </div>
                </td>
                <td className={`px-2 py-3 text-center text-base font-semibold tabular-nums ${avgCls(s.average)}`}>{num(s.average)}</td>
                {r.class_average && <td className="hidden px-2 py-3 text-center tabular-nums text-slate-600 sm:table-cell">{num(s.class_average)}</td>}
                <td className="hidden px-4 py-3 md:table-cell">
                  {s.grades.length === 0 ? (
                    <span className="text-xs text-slate-400">{t("releve.noGradeYet")}</span>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">{s.grades.map((g) => <GradeChip key={g.id} g={g} parentOf={parentOf} neorys={s.neorys} />)}</div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
          <tfoot className="border-t-2 border-slate-200 bg-slate-50">
            <tr>
              <td className="px-4 py-3 font-semibold text-slate-900">{t("releve.general")}</td>
              <td className={`px-2 py-3 text-center text-base font-bold tabular-nums ${avgCls(r.average)}`}>{num(r.average)}</td>
              {r.class_average && <td className="hidden sm:table-cell" />}
              <td className="hidden md:table-cell" />
            </tr>
          </tfoot>
        </table>
      </div>
      <ul className="space-y-1 text-xs text-slate-600">
        <li>{t("releve.scale", { max: fmtNumber(r.max), pass: fmtNumber(r.pass_mark) })}</li>
        {parentOf ? (
          <>
            <li><span className="rounded bg-rose-50 px-1 text-rose-700 ring-1 ring-rose-300">🧭</span> {t("releve.legendParent")}</li>
            <li><span className="rounded bg-violet-50 px-1 text-[10px] font-semibold text-violet-700 ring-1 ring-violet-200">NEORYS</span> {t("releve.legendNeorys")}</li>
          </>
        ) : (
          <>
            <li><span className="rounded bg-rose-50 px-1 text-rose-700 ring-1 ring-rose-300">🧭</span> {t("releve.legendStudent")}</li>
            <li>{t("releve.legendSubject")}</li>
            <li><span className="rounded bg-violet-50 px-1 text-[10px] font-semibold text-violet-700 ring-1 ring-violet-200">NEORYS</span> {t("releve.legendNeorys")}</li>
          </>
        )}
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
      <p className="text-sm text-slate-600">{t("vdc.followChild", { name: q.data!.display_name ?? child.display_name, class: q.data!.groups ?? child.groups })}</p>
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
