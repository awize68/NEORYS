import { useQuery } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Card, DiagPill, ErrorBox, Loading, MasteryPill, Pill, SessionPicker, Tag } from "../components/ui";
import { api, type Dashboard as D, type MasteryState } from "../lib/api";
import { ACTION, MASTERY, MASTERY_ORDER, RECO_STATUS } from "../lib/labels";

export default function Dashboard() {
  const { courseCode = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const session = params.get("seance");
  const q = useQuery({
    queryKey: ["dashboard", courseCode, session],
    queryFn: () => api<D>(`/api/courses/${courseCode}/dashboard${session ? `?session=${session}` : ""}`),
  });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const d = q.data!;
  const n = d.students.length;
  const studentLink = (id: string) => `/cours/${courseCode}/eleves/${id}${d.session ? `?seance=${d.session}` : ""}`;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm text-slate-500">{d.course.label}</p>
          <h1 className="text-2xl font-semibold text-slate-900">{d.pack.title}</h1>
        </div>
        <SessionPicker sessions={d.sessions} value={d.session} onChange={(s) => setParams({ seance: s })} />
      </div>

      {d.alerts.map((a) => (
        <div key={a.competency} className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <strong>Couverture :</strong> {a.message}
        </div>
      ))}

      <Card
        title="Compétences de la classe"
        actions={
          <div className="flex gap-3 text-xs text-slate-500">
            {MASTERY_ORDER.map((s) => (
              <span key={s} className="flex items-center gap-1">
                <span className={`h-2 w-2 rounded-full ${MASTERY[s].dot}`} />
                {MASTERY[s].label}
              </span>
            ))}
          </div>
        }
      >
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-slate-500">
                <th className="py-2 pr-4 font-medium">Élève</th>
                {d.competencies.map((c) => (
                  <th key={c.code} className="px-2 py-2 font-medium" title={c.label}>
                    <span className="font-semibold text-slate-700">{c.code}</span>
                    <span className="block max-w-36 truncate font-normal">{c.label}</span>
                  </th>
                ))}
                <th className="px-2 py-2 font-medium">Hypothèses</th>
              </tr>
            </thead>
            <tbody>
              {d.students.map((s) => (
                <tr key={s.id} className="border-t border-slate-100 align-top">
                  <td className="py-3 pr-4">
                    <Link to={studentLink(s.id)} className="font-medium text-brand-700 hover:underline">
                      {s.pseudonym ?? s.name}
                    </Link>
                    {s.needs_attention && <span className="ml-2 text-xs text-rose-600">● attention</span>}
                  </td>
                  {d.competencies.map((c) => (
                    <td key={c.code} className="px-2 py-3">
                      <MasteryPill state={s.mastery[c.code]} />
                    </td>
                  ))}
                  <td className="space-y-1 px-2 py-3">
                    {s.diagnostics.length === 0 && <span className="text-xs text-slate-400">—</span>}
                    {s.diagnostics.map((g) => (
                      <div key={g.misconception} className="flex items-center gap-1 text-xs">
                        <span className="font-mono text-slate-600">{g.misconception}</span>
                        <DiagPill status={g.status} />
                      </div>
                    ))}
                  </td>
                </tr>
              ))}
              <tr className="border-t border-slate-200 text-xs text-slate-500">
                <td className="py-3 pr-4">Répartition</td>
                {d.competencies.map((c) => (
                  <td key={c.code} className="px-2 py-3">
                    <div className="flex h-2 w-28 overflow-hidden rounded-full bg-slate-100">
                      {MASTERY_ORDER.map((st) => {
                        const k = d.distribution[c.code]?.[st as MasteryState] ?? 0;
                        return k ? <div key={st} className={MASTERY[st].dot} style={{ width: `${(100 * k) / n}%` }} title={`${MASTERY[st].label} : ${k}`} /> : null;
                      })}
                    </div>
                  </td>
                ))}
                <td />
              </tr>
            </tbody>
          </table>
        </div>
      </Card>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Erreurs types observées" className="lg:col-span-1">
          {d.class_misconceptions.length === 0 ? (
            <p className="text-sm text-slate-500">Aucune erreur type reconnue.</p>
          ) : (
            <ul className="space-y-3">
              {d.class_misconceptions.map((x) => (
                <li key={x.code} className="text-sm">
                  <div className="flex items-start justify-between gap-2">
                    <span>
                      <span className="mr-1 font-mono text-xs text-slate-500">{x.code}</span>
                      {x.label}
                    </span>
                    <Tag kind="rule" />
                  </div>
                  <p className="mt-0.5 text-xs text-slate-500">
                    {x.students.length} élève{x.students.length > 1 ? "s" : ""} ({x.students.join(", ")}) · {x.occurrences} occurrence
                    {x.occurrences > 1 ? "s" : ""}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Décisions du tuteur" className="lg:col-span-2" actions={<Tag kind="rule" />}>
          {d.decisions.length === 0 ? (
            <p className="text-sm text-slate-500">Aucune décision pour l'instant.</p>
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs text-slate-500">
                  <th className="pb-2 font-medium">Élève</th>
                  <th className="pb-2 font-medium">Hypothèse</th>
                  <th className="pb-2 font-medium">Décision</th>
                  <th className="pb-2 font-medium">Pourquoi</th>
                  <th className="pb-2 font-medium">Statut actuel</th>
                </tr>
              </thead>
              <tbody>
                {d.decisions.map((r) => (
                  <tr key={r.id} className="border-t border-slate-100 align-top">
                    <td className="py-2 pr-3">
                      <Link to={studentLink(r.student_id!)} className="text-brand-700 hover:underline">
                        {r.student}
                      </Link>
                      <span className="block text-xs text-slate-400">{r.session}</span>
                    </td>
                    <td className="py-2 pr-3">
                      <span className="font-mono text-xs text-slate-500">{r.misconception}</span>
                      <span className="block text-xs text-slate-500">{r.misconception_label}</span>
                    </td>
                    <td className="py-2 pr-3">
                      <span className="font-medium">{ACTION[r.action] ?? r.action}</span>
                      <span className="block text-xs text-slate-600">
                        {r.intervention ? `${r.intervention} ${r.intervention_label}` : r.activity ? `${r.activity} : ${r.activity_label}` : ""}
                      </span>
                    </td>
                    <td className="py-2 pr-3 text-xs text-slate-600">{r.rationale}</td>
                    <td className="py-2">
                      <Pill>{RECO_STATUS[r.status] ?? r.status}</Pill>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="mt-3 text-xs text-slate-400">Le tuteur ne choisit que parmi les interventions et activités du référentiel validé par l'enseignant.</p>
        </Card>
      </div>
    </div>
  );
}
