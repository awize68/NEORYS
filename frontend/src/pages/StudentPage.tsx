import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Card, DiagPill, ErrorBox, Loading, MasteryPill, NumberLineView, Pill, SessionPicker, Tag } from "../components/ui";
import { api, type Decision, type HintSummary, type HintTrace, type StudentProfile, type TraceEvent, type WhyOut } from "../lib/api";
import { StudentStatePill } from "./MyProgress";
import { ACTION, CONFIDENCE, DETECTOR, DIAG_STATUS, EVIDENCE_KIND, MASTERY, RECO_STATUS, ROLE, pretty } from "../lib/labels";

export default function StudentPage({ self = false }: { self?: boolean }) {
  const { courseCode, studentId } = useParams();
  const [params, setParams] = useSearchParams();
  const session = params.get("seance");
  const sid = self ? "me" : studentId!;
  const qs = new URLSearchParams();
  if (courseCode) qs.set("course", courseCode);
  if (session) qs.set("session", session);
  const q = useQuery({
    queryKey: ["student", sid, courseCode, session],
    queryFn: () => api<StudentProfile>(`/api/students/${sid}?${qs}`),
  });
  const [why, setWhy] = useState<string | null>(null);
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const p = q.data!;
  const name = p.student.pseudonym ?? p.student.name;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          {self && (
            <Link to="/moi" className="text-sm text-brand-700 hover:underline">
              ← Mon parcours
            </Link>
          )}
          {!self && courseCode && (
            <Link to={`/cours/${courseCode}${session ? `?seance=${session}` : ""}`} className="text-sm text-brand-700 hover:underline">
              ← {p.course.label}
            </Link>
          )}
          <h1 className="text-2xl font-semibold text-slate-900">{self ? "Le détail de mes exercices" : `Fiche élève : ${name}`}</h1>
          <p className="text-sm text-slate-500">
            {self ? "Ce que tes exercices montrent, compétence par compétence. Pas de note." : "Profil recalculé à partir des traces ; aucune note globale."}
          </p>
        </div>
        <SessionPicker sessions={p.sessions} value={p.session} onChange={(s) => setParams({ seance: s })} />
      </div>

      <Card title={self ? "Mes compétences" : "Profil de compétences"} actions={self ? undefined : <Tag kind="rule" />}>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {p.competencies.map((c) => {
            const m = p.mastery[c.code];
            return (
              <div key={c.code} className={`rounded-lg border p-3 ${why === c.code ? "border-brand-500 ring-2 ring-brand-100" : "border-slate-200"}`}>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    {!self && <span className="font-mono text-xs text-slate-500">{c.code}</span>}
                    <p className="text-sm font-medium text-slate-800">{c.label}</p>
                  </div>
                  {self ? <StudentStatePill state={m.state} /> : <MasteryPill state={m.state} />}
                </div>
                <div className="mt-2 flex items-center gap-1">
                  {p.history[c.code]?.map((h) => (
                    <span key={h.session} title={`${h.session} : ${MASTERY[h.state].label}`} className={`h-1.5 flex-1 rounded-full ${MASTERY[h.state].dot}`} />
                  ))}
                </div>
                <div className="mt-2 flex items-center justify-between text-xs text-slate-500">
                  <span>
                    {self
                      ? `${m.evidence_count} exercice${m.evidence_count > 1 ? "s" : ""} pris en compte`
                      : `${m.evidence_count} preuve${m.evidence_count > 1 ? "s" : ""} · poids positif ${m.positive_weight}`}
                  </span>
                  {!self && (
                    <button type="button" className="text-brand-700 hover:underline" onClick={() => setWhy(why === c.code ? null : c.code)}>
                      Pourquoi ?
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
        {why && <WhyPanel studentId={sid} course={p.course.code} session={p.session} competency={why} onClose={() => setWhy(null)} />}
      </Card>

      {/* L'élève ne voit ni les hypothèses de diagnostic brutes ni les décisions du tuteur (cahier des charges §2). */}
      {!self && (
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Hypothèses de difficulté">
          {p.diagnostics.length === 0 ? (
            <p className="text-sm text-slate-500">Aucune hypothèse formulée.</p>
          ) : (
            <ul className="space-y-4">
              {p.diagnostics.map((d) => (
                <li key={d.id} className="rounded-lg border border-slate-200 p-3">
                  <div className="flex items-start justify-between gap-2">
                    <p className="text-sm font-medium">
                      <span className="mr-1 font-mono text-xs text-slate-500">{d.misconception}</span>
                      {d.label}
                    </p>
                    <DiagPill status={d.status} />
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    Confiance {CONFIDENCE[d.confidence]} · compétences {d.competencies.join(", ")} · cause probable : {d.likely_cause}
                  </p>
                  <ol className="mt-2 flex flex-wrap items-center gap-1 text-xs">
                    {d.transitions.map((t, i) => (
                      <li key={i} className="flex items-center gap-1">
                        {i > 0 && <span className="text-slate-300">→</span>}
                        <span className="rounded bg-slate-100 px-1.5 py-0.5" title={`règle ${t.rule ?? ""}`}>
                          {DIAG_STATUS[t.to]?.label ?? t.to} <span className="text-slate-400">({t.event ?? t.session})</span>
                        </span>
                      </li>
                    ))}
                  </ol>
                  {d.supports.length > 0 && <p className="mt-1 text-xs text-slate-500">Appuyée par : {d.supports.join(", ")}</p>}
                  {d.contradicts.length > 0 && <p className="text-xs text-slate-500">Contredite par : {d.contradicts.join(", ")}</p>}
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Accompagnement proposé par le tuteur" actions={<Tag kind="rule" />}>
          {p.recommendations.length === 0 ? (
            <p className="text-sm text-slate-500">Aucune décision.</p>
          ) : (
            <ul className="space-y-3">
              {p.recommendations.map((r) => (
                <RecoItem key={r.id} r={r} studentId={sid} course={p.course.code} />
              ))}
            </ul>
          )}
        </Card>
      </div>
      )}

      {p.hints && !self && <HintsCard s={p.hints} self={self} />}

      <Card title={self ? `Mes exercices (${p.events.length})` : `Traces d'apprentissage (${p.events.length})`}>
        <div className="space-y-3">
          {p.events.map((e) => (
            <TraceItem key={e.id} e={e} self={self} />
          ))}
        </div>
      </Card>
    </div>
  );
}

function RecoItem({ r, studentId, course }: { r: Decision; studentId: string; course: string }) {
  const [open, setOpen] = useState(false);
  const expl = useQuery({
    queryKey: ["explanation", r.id],
    queryFn: () =>
      api<{ text: string; provenance: { prompt: string; replayed: boolean; model: string } }>(
        `/api/students/${studentId}/recommendations/${r.id}/explanation?course=${course}`,
      ),
    enabled: open && !!r.intervention,
  });
  return (
    <li className="rounded-lg border border-slate-200 p-3 text-sm">
      <div className="flex items-start justify-between gap-2">
        <p>
          <span className="font-medium">{ACTION[r.action] ?? r.action}</span>{" "}
          {r.intervention ? `${r.intervention} « ${r.intervention_label} »` : r.activity ? `${r.activity}` : ""}
          <span className="ml-1 text-xs text-slate-400">({r.misconception}, {r.session})</span>
        </p>
        <Pill>{RECO_STATUS[r.status] ?? r.status}</Pill>
      </div>
      {r.activity_statement && <p className="mt-1 text-xs text-slate-600">{r.activity_statement}</p>}
      <p className="mt-1 text-xs text-slate-500">{r.rationale}</p>
      {r.outcome && <p className="text-xs text-slate-500">Résultat : {r.outcome}</p>}
      {r.intervention && (
        <button type="button" className="mt-2 text-xs text-brand-700 hover:underline" onClick={() => setOpen(!open)}>
          {open ? "Masquer l'explication" : "Explication pour l'élève"}
        </button>
      )}
      {open && expl.data && (
        <div className="mt-2 rounded-md bg-fuchsia-50/50 p-3 text-xs text-slate-700">
          <div className="mb-1 flex items-center gap-2">
            <Tag kind="ai" />
            <span className="text-slate-500">
              {expl.data.provenance.prompt}
              {expl.data.provenance.replayed && " · rejouée hors ligne (texte validé du catalogue)"}
            </span>
          </div>
          <p className="whitespace-pre-line">{expl.data.text}</p>
        </div>
      )}
    </li>
  );
}

export function TraceItem({ e, self = false }: { e: TraceEvent; self?: boolean }) {
  const a = e.analysis;
  const ok = a?.correct;
  return (
    <details className="group rounded-lg border border-slate-200 open:bg-slate-50/50">
      <summary className="flex cursor-pointer list-none items-center gap-3 px-3 py-2 text-sm">
        <span className={`h-2 w-2 shrink-0 rounded-full ${ok ? "bg-emerald-500" : "bg-rose-500"}`} />
        {!self && <span className="w-20 shrink-0 font-mono text-xs text-slate-500">{e.code ?? "nouvelle"}</span>}
        <span className="w-10 shrink-0 text-xs text-slate-400">{e.session}</span>
        {!self && <span className="w-14 shrink-0 font-mono text-xs">{e.activity.code}</span>}
        <span className="flex-1 truncate text-slate-700">{e.activity.statement}</span>
        {!self && a?.misconception && <Pill cls="bg-rose-50 text-rose-700 ring-rose-200">{a.misconception}</Pill>}
        {e.hints?.length > 0 && (
          <Pill cls="bg-amber-50 text-amber-800 ring-amber-200" title="Indices demandés au tuteur pendant cet essai (niveau le plus précis)">
            {e.hint_level === 5 ? "solution vue" : `${e.hints.length} indice${e.hints.length > 1 ? "s" : ""} · niv. ${e.hint_level}`}
          </Pill>
        )}
        {!self && <span className="text-xs text-slate-400">{ROLE[e.activity.role] ?? e.activity.role}</span>}
      </summary>
      <div className="grid gap-4 border-t border-slate-100 px-3 py-3 md:grid-cols-2">
        <div>
          {e.steps && e.steps.length > 0 ? (
            <ol className="space-y-1 font-mono text-sm">
              {e.steps.map((line, i) => {
                const bad = a?.rupture_line === i;
                const lineOk = a?.line_results?.[i] ?? true;
                return (
                  <li key={i} className={`flex items-center gap-2 rounded px-2 py-0.5 ${bad ? "bg-rose-100 text-rose-800" : !lineOk ? "text-rose-700" : ""}`}>
                    <span className="w-4 text-xs text-slate-400">{i + 1}</span>
                    <span className="flex-1">{pretty(line)}</span>
                    {a?.line_solutions?.[i] && <span className="text-xs text-slate-500">{a.line_solutions[i]}</span>}
                    {bad && <span className="text-xs">{self ? "← ici" : "← rupture"}</span>}
                  </li>
                );
              })}
            </ol>
          ) : (
            <p className="text-sm">
              Réponse : <span className="font-mono">{e.final_answer ?? (e.boolean_answer !== null ? (e.boolean_answer ? "vrai / oui" : "faux / non") : JSON.stringify(e.form_answer))}</span>
              {e.input_mode === "final" && <span className="ml-2 text-xs text-slate-400">(sans étapes)</span>}
            </p>
          )}
          {e.number_line && (
            <div className="mt-2">
              <p className="text-xs text-slate-500">Représentation sur la droite graduée :</p>
              <NumberLineView nl={e.number_line} />
            </div>
          )}
          {e.context_answer !== null && <p className="mt-1 text-sm">Conclusion : {e.context_answer}</p>}
        </div>
        <div className="space-y-2 text-sm">
          {a && (
            <>
              <p>
                {!self && <Tag kind="rule" />} <span className="ml-1 font-medium">{a.correct ? "Réponse juste" : "Réponse à revoir"}</span>
                {a.expected_solution && <span className="ml-2 text-xs text-slate-500">attendu : {a.expected_solution}</span>}
              </p>
              {a.rupture_line !== null && (
                <p className="text-xs text-slate-600">
                  {self
                    ? `L'erreur est à la ligne ${a.rupture_line + 1} : elle n'a plus les mêmes solutions que la ligne d'avant.`
                    : `L'ensemble des solutions change à la ligne ${a.rupture_line + 1} : l'équivalence est rompue.`}
                </p>
              )}
              {!self && a.misconception && (
                <p className="text-xs text-slate-600">
                  Erreur type <strong>{a.misconception}</strong> {a.misconception_label} — {DETECTOR[a.detector ?? ""] ?? a.detector}.
                </p>
              )}
              {a.message && <p className="text-xs text-amber-700">{a.message}</p>}
              {!self && <p className="text-xs text-slate-400">Moteur {a.engine}</p>}
            </>
          )}
          {!self && e.evidence.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {e.evidence.map((v, i) => (
                <Pill
                  key={i}
                  cls={v.polarity > 0 ? "bg-emerald-50 text-emerald-700 ring-emerald-200" : "bg-rose-50 text-rose-700 ring-rose-200"}
                  title={EVIDENCE_KIND[v.kind] + (v.hint_level ? ` — réussite avec un indice de niveau ${v.hint_level} : poids réduit` : "")}
                >
                  {v.competency} {v.polarity > 0 ? "+" : "−"}
                  {v.weight}
                  {v.polarity > 0 && v.hint_level ? " (aidé)" : ""}
                </Pill>
              ))}
            </div>
          )}
          {e.hints?.length > 0 && <HintList hints={e.hints} self={self} />}
        </div>
      </div>
    </details>
  );
}

const HINT_LEVEL_CLS: Record<number, string> = {
  1: "bg-sky-100 text-sky-800",
  2: "bg-indigo-100 text-indigo-800",
  3: "bg-violet-100 text-violet-800",
  4: "bg-amber-100 text-amber-900",
  5: "bg-slate-700 text-white",
};

function HintList({ hints, self = false }: { hints: HintTrace[]; self?: boolean }) {
  return (
    <div className="rounded-md border border-amber-200 bg-amber-50/40 p-2">
      <p className="mb-1 text-xs font-medium text-amber-900">{self ? "Les indices que tu as demandés" : "Indices demandés au tuteur pendant cet essai"}</p>
      <ol className="space-y-1">
        {hints.map((h) => (
          <li key={h.id} className="flex items-start gap-2 text-xs text-slate-700">
            <span className={`shrink-0 rounded px-1.5 py-0.5 font-medium ${HINT_LEVEL_CLS[h.level] ?? ""}`}>
              {h.level} · {h.level_label}
            </span>
            <span className="flex-1">
              {!self && h.misconception && <span className="mr-1 font-mono text-rose-700">{h.misconception}</span>}
              {h.line !== null && <span className="mr-1 text-slate-500">(ligne {h.line + 1})</span>}
              {h.level === 5
                ? `La solution rédigée a été affichée${h.reason ? ` (${h.reason.replace(/^Tu as /, "l'élève a ").replace(/^Tu cherches/, "l'élève cherchait").replace(/\.$/, "")})` : ""}${h.twin ? ` ; exercice semblable proposé : ${h.twin}` : ""}.`
                : h.text}
              {h.rephrased && <span className="ml-1 text-slate-400">· reformulé par l'IA à sa demande</span>}
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}

function HintsCard({ s, self }: { s: HintSummary; self: boolean }) {
  return (
    <Card title={`Indices demandés au tuteur (${s.total})`} actions={<Tag kind="rule" />}>
      {s.total === 0 && !s.solutions_shown ? (
        <p className="text-sm text-slate-500">{self ? "Tu n'as pas encore demandé d'indice." : "Aucun indice demandé."}</p>
      ) : (
        <div className="space-y-4 text-sm">
          <div className="flex flex-wrap gap-2">
            {[1, 2, 3, 4].map((l) => (
              <span key={l} className={`rounded px-2 py-0.5 text-xs ${HINT_LEVEL_CLS[l]}`}>
                niveau {l} : {s.by_level[String(l)] ?? 0}
              </span>
            ))}
            <span className={`rounded px-2 py-0.5 text-xs ${HINT_LEVEL_CLS[5]}`}>solutions affichées : {s.solutions_shown ?? 0}</span>
          </div>
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-slate-500">
              <tr>
                <th className="py-1 font-normal">Difficulté</th>
                <th className="py-1 font-normal">Indices</th>
                <th className="py-1 font-normal">Exercices</th>
                <th className="py-1 font-normal">Niveau le plus précis</th>
              </tr>
            </thead>
            <tbody>
              {s.by_focus.map((f) => (
                <tr key={f.code} className="border-t border-slate-100">
                  <td className="py-1">
                    <span className="mr-1 font-mono text-xs text-slate-500">{f.code}</span>
                    {f.label}
                  </td>
                  <td className="py-1">{f.count}</td>
                  <td className="py-1">{f.attempts}</td>
                  <td className="py-1">{f.max_level}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {s.unsubmitted.length > 0 && (
            <div>
              <p className="mb-1 text-xs text-slate-500">Indices demandés sur des exercices non enregistrés (abandonnés ou en cours) :</p>
              <HintList hints={s.unsubmitted} />
            </div>
          )}
          <p className="text-xs text-slate-400">
            Une réussite obtenue avec des indices pèse moins dans le profil (facteur{" "}
            {Object.entries(s.policy.positive_factor)
              .filter(([k]) => k !== "0" && k !== "5")
              .map(([k, v]) => `×${v} au niveau ${k}`)
              .join(", ")}
            ) ; à partir du niveau {s.policy.not_strong_from_level}, elle ne compte plus comme preuve forte. Après une solution affichée, l'essai ne compte pas comme une réussite.
          </p>
        </div>
      )}
    </Card>
  );
}

function WhyPanel({ studentId, course, session, competency, onClose }: {
  studentId: string;
  course: string;
  session: string | null;
  competency: string;
  onClose: () => void;
}) {
  const q = useQuery({
    queryKey: ["why", studentId, course, session, competency],
    queryFn: () => api<WhyOut>(`/api/students/${studentId}/competencies/${competency}/evidence?course=${course}${session ? `&session=${session}` : ""}`),
  });
  if (!q.data) return null;
  const w = q.data;
  return (
    <div className="mt-4 rounded-lg border border-brand-100 bg-brand-50/40 p-4">
      <div className="flex items-start justify-between">
        <div>
          <p className="text-sm font-semibold">
            {w.competency.code} {w.competency.label} : {MASTERY[w.state].label}
          </p>
          <p className="text-xs text-slate-600">{w.explanation}</p>
        </div>
        <button type="button" onClick={onClose} className="text-xs text-slate-500 hover:underline">
          Fermer
        </button>
      </div>
      <table className="mt-3 w-full text-xs">
        <thead>
          <tr className="text-left text-slate-500">
            <th className="py-1 font-medium">Trace</th>
            <th className="py-1 font-medium">Séance</th>
            <th className="py-1 font-medium">Activité</th>
            <th className="py-1 font-medium">Nature de la preuve</th>
            <th className="py-1 text-right font-medium">Poids</th>
          </tr>
        </thead>
        <tbody>
          {w.evidence.map((e, i) => (
            <tr key={i} className={`border-t border-brand-100 ${e.in_window ? "" : "text-slate-400"}`}>
              <td className="py-1 font-mono">{e.event}</td>
              <td className="py-1">{e.session}</td>
              <td className="py-1 font-mono">{e.activity}</td>
              <td className="py-1">
                {EVIDENCE_KIND[e.kind] ?? e.kind}
                {e.misconception && ` (${e.misconception})`}
              </td>
              <td className={`py-1 text-right font-medium ${e.polarity > 0 ? "text-emerald-700" : "text-rose-700"}`}>
                {e.polarity > 0 ? "+" : "−"}
                {e.weight}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-xs text-slate-500">
        Politique de maîtrise v{w.policy.version} : seules les {w.policy.window} dernières preuves comptent (les plus anciennes sont grisées).
      </p>
    </div>
  );
}
