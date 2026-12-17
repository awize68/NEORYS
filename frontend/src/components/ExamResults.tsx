import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { fmtDate, fmtNumber, t } from "../i18n";
import { api } from "../lib/api";
import { Card } from "./ui";

/** Examens blancs des élèves de la classe (lot S10) : notes et questions les moins réussies, pour savoir quoi
 * reprendre en classe. N'apparaît qu'aux niveaux d'examen (3e, 1re, Tle…). */
type Results = {
  exams: { code: string; label: string }[]; scale_max: number | null;
  students: { id: string; name: string; mocks: { paper: string; score: number | null; points: number; on_scale: number | null; at: string }[] }[];
  papers: { id: string; title: string; students: number; points: number; average: number | null; average_on_scale: number | null;
    weakest: { number: string; statement: string; skills: string[]; success: number; n: number }[] }[];
};

export default function ExamResults({ courseCode, studentLink }: { courseCode: string; studentLink: (id: string) => string }) {
  const q = useQuery({ queryKey: ["exams", "class", courseCode], queryFn: () => api<Results>(`/api/exams/classes/${courseCode}/results`) });
  const r = q.data;
  if (!r || r.exams.length === 0) return null;
  const pct = (x: number) => `${Math.round(x * 100)} %`;
  const note = (v: number | null, pts: number, on: number | null) => (on !== null && r.scale_max ? `${fmtNumber(on)} / ${fmtNumber(r.scale_max)}` : `${fmtNumber(v ?? 0)} / ${fmtNumber(pts)}`);
  return (
    <Card title={t("exams.class.title", { exam: r.exams.map((e) => e.label).join(", ") })}>
      {r.papers.length === 0 ? (
        <p className="text-sm text-slate-500">{t("exams.class.none")}</p>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="space-y-4">
            {r.papers.map((p) => (
              <div key={p.id} className="space-y-2">
                <p className="text-sm font-medium text-slate-900">{p.title}</p>
                <p className="text-xs text-slate-500">
                  {t("exams.class.average", { count: p.students, note: p.average === null ? "—" : note(p.average, p.points, p.average_on_scale) })}
                </p>
                {p.weakest.length > 0 && (
                  <div className="rounded-md bg-amber-50 p-3 text-sm text-amber-950">
                    <p className="font-medium">{t("exams.class.weakest")}</p>
                    <ul className="mt-1 space-y-1">
                      {p.weakest.map((w) => (
                        <li key={w.number}>
                          <span className="font-semibold">{w.number}</span> · {pct(w.success)} · {w.statement}
                          {w.skills.length > 0 && <span className="text-amber-800"> ({w.skills.join(", ")})</span>}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            ))}
          </div>
          <table className="w-full text-sm">
            <thead><tr className="text-start text-xs text-slate-500"><th className="py-1 text-start font-medium">{t("exams.class.student")}</th><th className="py-1 text-start font-medium">{t("exams.class.lastMock")}</th></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {r.students.map((s) => (
                <tr key={s.id}>
                  <td className="py-1.5"><Link className="text-brand-700 hover:underline" to={studentLink(s.id)}>{s.name}</Link></td>
                  <td className="py-1.5 text-slate-700">
                    {s.mocks[0] ? <>{note(s.mocks[0].score, s.mocks[0].points, s.mocks[0].on_scale)} <span className="text-xs text-slate-400">· {fmtDate(s.mocks[0].at)} · {t("exams.class.count", { count: s.mocks.length })}</span></>
                      : <span className="text-slate-400">—</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
