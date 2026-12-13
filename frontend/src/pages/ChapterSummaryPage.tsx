import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useLocation, useParams, useSearchParams } from "react-router-dom";
import { Card, ErrorBox, Loading, NumberLineView, Pill } from "../components/ui";
import { api, type ChapterSummary, type MethodOut, type WorkedExampleOut } from "../lib/api";
import { pretty } from "../lib/labels";
import { StudentStatePill } from "./MyProgress";

/** Résumé de cours d'un chapitre, côté élève : l'essentiel, les méthodes, les astuces, des exemples résolus. */
export default function ChapterSummaryPage() {
  const { packCode } = useParams();
  const [params] = useSearchParams();
  const qs = new URLSearchParams();
  const course = params.get("cours");
  if (course) qs.set("course", course);
  const q = useQuery({
    queryKey: ["summary", packCode, course],
    queryFn: () => api<ChapterSummary>(`/api/students/me/chapters/${packCode}/summary?${qs}`),
  });
  // Lien direct vers une fiche méthode (#MT1), par exemple depuis un indice du tuteur.
  const { hash } = useLocation();
  useEffect(() => {
    if (q.data && hash) document.getElementById(hash.slice(1))?.scrollIntoView({ behavior: "smooth" });
  }, [q.data, hash]);
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const d = q.data!;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Link to="/moi" className="text-sm text-brand-700 hover:underline print:hidden">
            ← Mon parcours
          </Link>
          <h1 className="text-2xl font-semibold text-slate-900">Résumé de cours : {d.chapter.title}</h1>
          <p className="text-sm text-slate-500">L'essentiel, les méthodes pas à pas et des exemples résolus. Chaque calcul affiché a été vérifié par l'ordinateur.</p>
        </div>
        <button type="button" onClick={() => window.print()} className="rounded-md border border-slate-200 px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-50 print:hidden">
          Imprimer la fiche
        </button>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Ce que je dois savoir faire">
          <ul className="space-y-2">
            {d.objectives.map((o) => (
              <li key={o.code} className="flex items-start justify-between gap-3 text-sm">
                <span className="text-slate-700">{o.label}</span>
                <StudentStatePill state={o.state} label={o.state_label} />
              </li>
            ))}
          </ul>
        </Card>
        <Card title="À retenir pour toi">
          {d.focus.length === 0 ? (
            <p className="text-sm text-slate-600">
              Aucun piège en cours chez toi pour l'instant : bravo ! Les astuces marquées « déjà surmonté » te rappellent ceux que tu as dépassés.
            </p>
          ) : (
            <>
              <p className="mb-2 text-sm text-slate-600">D'après tes derniers exercices, ces astuces t'aideront le plus :</p>
              <ul className="space-y-2">
                {d.focus.map((f) => (
                  <li key={f.text} className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900 ring-1 ring-amber-200">
                    {f.text}
                    <span className="mt-1 block text-xs text-amber-700">Méthode : {f.method}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </Card>
      </div>

      {d.essentials.length > 0 && (
        <Card title="L'essentiel">
          <div className="grid gap-4 md:grid-cols-3">
            {d.essentials.map((e) => (
              <div key={e.code}>
                <h3 className="text-sm font-semibold text-slate-800">{e.label}</h3>
                <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-slate-700">
                  {e.points.map((p) => (
                    <li key={p}>{p}</li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </Card>
      )}

      {d.methods.map((mt) => (
        <MethodCard key={mt.code} mt={mt} />
      ))}

      {d.vocabulary.length > 0 && (
        <Card title="Vocabulaire">
          <dl className="grid gap-x-6 gap-y-2 text-sm md:grid-cols-2">
            {d.vocabulary.map((v) => (
              <div key={v.label}>
                <dt className="font-medium text-slate-800">{v.label}</dt>
                <dd className="text-slate-600">{v.definition}</dd>
              </div>
            ))}
          </dl>
        </Card>
      )}
    </div>
  );
}

function MethodCard({ mt }: { mt: MethodOut }) {
  return (
    <Card
      id={mt.code}
      className="break-inside-avoid"
      title={
        <span className="flex items-center gap-2">
          Méthode : {mt.label}
          {mt.for_you && <Pill cls="bg-amber-50 text-amber-800 ring-amber-200">Pour toi</Pill>}
        </span>
      }
    >
      {mt.summary && <p className="text-sm text-slate-700">{mt.summary}</p>}
      <div className="mt-4 grid gap-6 lg:grid-cols-2">
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Pas à pas</h3>
          <ol className="mt-2 list-decimal space-y-1 pl-5 text-sm text-slate-700">
            {mt.steps.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ol>
          <h3 className="mt-4 text-xs font-semibold uppercase tracking-wide text-slate-500">Astuces</h3>
          <ul className="mt-2 space-y-2">
            {mt.tips.map((t) => (
              <li
                key={t.text}
                className={`rounded-md p-2 text-sm ${t.for_you ? "bg-amber-50 text-amber-900 ring-1 ring-amber-200" : t.overcome ? "bg-emerald-50/60 text-slate-700" : "bg-slate-50 text-slate-700"}`}
              >
                {t.for_you && <span className="mr-1 font-semibold">Pour toi :</span>}
                {t.text}
                {t.overcome && <span className="ml-1 text-xs font-medium text-emerald-700">✓ piège déjà surmonté</span>}
              </li>
            ))}
          </ul>
        </div>
        <div className="space-y-4">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Exemples résolus</h3>
          {mt.examples.map((ex) => (
            <Example key={ex.statement} ex={ex} />
          ))}
        </div>
      </div>
    </Card>
  );
}

export function Example({ ex }: { ex: WorkedExampleOut }) {
  const c = ex.check;
  return (
    <div className="rounded-lg border border-slate-200 p-3">
      <p className="text-sm font-medium text-slate-800">{ex.statement}</p>
      <ol className="mt-2 space-y-1">
        {ex.lines.map((l, i) => (
          <li key={i} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)] items-baseline gap-3 text-sm">
            <span className="font-mono text-slate-900">{pretty(l.text)}</span>
            {l.comment && <span className="text-xs text-slate-500">{l.comment}</span>}
          </li>
        ))}
      </ol>
      {ex.number_line && (
        <div className="mt-2">
          <NumberLineView nl={ex.number_line} />
        </div>
      )}
      {ex.conclusion && <p className="mt-2 text-sm font-medium text-slate-800">{ex.conclusion}</p>}
      {c && (
        <p className="mt-2 rounded bg-emerald-50 px-2 py-1 text-xs text-emerald-800">
          {c.kind === "substitution" ? (
            <>
              Vérification avec x = {pretty(c.value)} : {pretty(c.left)} = {pretty(c.left_value)}
              {c.right !== c.right_value ? ` et ${pretty(c.right)} = ${pretty(c.right_value)}` : ""} : les deux membres valent {pretty(c.right_value)} ✓
            </>
          ) : (
            <>
              Contrôle avec x = {pretty(c.value)}, qui fait partie des solutions ({pretty(c.solution)}) : {pretty(c.left)} = {pretty(c.left_value)}, et{" "}
              {pretty(`${c.left_value} ${c.op} ${c.right_value}`)} est vrai ✓
            </>
          )}
        </p>
      )}
      <p className="mt-1 text-[10px] text-slate-400" title={ex.verified_by}>
        Calculs vérifiés par SymPy
      </p>
    </div>
  );
}
