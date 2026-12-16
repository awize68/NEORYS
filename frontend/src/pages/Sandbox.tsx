import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { HintCard } from "../components/HintCard";
import { Card, ErrorBox, Loading, NumberLineView, Pill, Tag } from "../components/ui";
import { api, type HintOut, type NumberLine, type PreviewOut, type SandboxActivity } from "../lib/api";
import { useAuth } from "../lib/auth";
import { DETECTOR, ROLE, pretty } from "../lib/labels";

const EXAMPLES: Record<string, string[]> = {
  E01: ["3x + 5 = 20", "3x = 20 + 5", "3x = 25", "x = 25/3"],
  E10: ["-2x < 6", "x < 6/(-2)", "x < -3"],
  E06: ["-3x + 4 = 10", "-3x = 6", "x = 2"],
};

export default function Sandbox() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const acts = useQuery({ queryKey: ["sandbox-activities"], queryFn: () => api<SandboxActivity[]>("/api/analysis/activities") });
  const [code, setCode] = useState("E01");
  const [text, setText] = useState(EXAMPLES.E01.join("\n"));
  const [useNl, setUseNl] = useState(false);
  const [nl, setNl] = useState<NumberLine>({ bound: "", closed: false, side: "right" });
  const [context, setContext] = useState("");
  const [saved, setSaved] = useState<string | null>(null);
  const [hints, setHints] = useState<HintOut[]>([]);
  const act = acts.data?.find((a) => a.code === code);

  useEffect(() => {
    setText((EXAMPLES[code] ?? [act?.relation ?? ""]).map(pretty).join("\n"));
    setUseNl(!!act?.has_number_line);
    setNl({ bound: "", closed: false, side: "right" });
    setContext("");
    setSaved(null);
    setHints([]);
  }, [code, act?.relation, act?.has_number_line]);

  const body = () => ({
    activity: code,
    steps: text.split("\n").map((s) => s.trim()).filter(Boolean),
    number_line: useNl && nl.bound ? nl : null,
    context_answer: context ? Number(context) : null,
  });
  const preview = useMutation({
    mutationFn: () => api<PreviewOut>("/api/analysis/preview", { method: "POST", body: JSON.stringify(body()) }),
  });
  // Aperçu de l'échelle d'indices que verrait l'élève (rien n'est enregistré).
  const hintPreview = useMutation({
    mutationFn: () => {
      const previous: Record<string, number> = {};
      for (const h of hints) if (h.focus && h.level > 0) previous[h.focus] = Math.max(previous[h.focus] ?? 0, h.level);
      return api<HintOut>("/api/tutor/hints/preview", { method: "POST", body: JSON.stringify({ ...body(), previous }) });
    },
    onSuccess: (h) => setHints((hs) => [...hs, h]),
  });
  const submit = useMutation({
    mutationFn: () => api<{ created_event: string }>("/api/students/me/attempts", { method: "POST", body: JSON.stringify(body()) }),
    onSuccess: () => {
      setSaved("Réponse enregistrée : ton parcours a été mis à jour.");
      void qc.invalidateQueries({ queryKey: ["student"] });
    },
  });

  if (acts.isLoading) return <Loading />;
  if (acts.error) return <ErrorBox error={acts.error} />;
  const res = preview.data;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">{user?.role === "student" ? "M'exercer" : "Analyser une réponse"}</h1>
        <p className="text-sm text-slate-500">
          Le moteur vérifie chaque ligne avec SymPy : il repère où l'équivalence se casse, puis reconnaît l'erreur type par une transformation fautive cataloguée. Aucun modèle de langage n'intervient dans la correction.
        </p>
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Réponse de l'élève">
          <div className="space-y-4 text-sm">
            <label className="block">
              <span className="text-slate-600">Activité</span>
              <select className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2" value={code} onChange={(e) => setCode(e.target.value)}>
                {acts.data!.map((a) => (
                  <option key={a.code} value={a.code}>
                    {a.code} ({ROLE[a.role] ?? a.role}) : {a.statement}
                  </option>
                ))}
              </select>
            </label>
            {act && <p className="rounded-md bg-slate-50 p-3 text-slate-700">{act.statement}</p>}
            <label className="block">
              <span className="text-slate-600">Étapes de calcul, une par ligne (la 1re recopie l'énoncé)</span>
              <textarea rows={5} className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 font-mono" value={text} onChange={(e) => setText(e.target.value)} />
              <span className="text-xs text-slate-400">On peut écrire 3x, ⩽, ⩾, &lt;=, &gt;=, −, ×, ÷ et la virgule décimale.</span>
            </label>
            {act?.has_number_line && (
              <fieldset className="rounded-md border border-slate-200 p-3">
                <legend className="px-1 text-slate-600">
                  <label className="flex items-center gap-2">
                    <input type="checkbox" checked={useNl} onChange={(e) => setUseNl(e.target.checked)} /> Représentation sur la droite graduée
                  </label>
                </legend>
                {useNl && (
                  <div className="flex flex-wrap items-center gap-3">
                    <label>
                      Borne <input className="ms-1 w-20 rounded border border-slate-300 px-2 py-1" value={nl.bound} onChange={(e) => setNl({ ...nl, bound: e.target.value })} />
                    </label>
                    <label className="flex items-center gap-1">
                      <input type="checkbox" checked={nl.closed} onChange={(e) => setNl({ ...nl, closed: e.target.checked })} /> borne incluse
                    </label>
                    <select className="rounded border border-slate-300 px-2 py-1" value={nl.side} onChange={(e) => setNl({ ...nl, side: e.target.value as NumberLine["side"] })}>
                      <option value="right">solutions à droite</option>
                      <option value="left">solutions à gauche</option>
                    </select>
                    {nl.bound && <NumberLineView nl={nl} />}
                  </div>
                )}
              </fieldset>
            )}
            {act?.has_context && (
              <label className="block">
                <span className="text-slate-600">Conclusion (nombre entier)</span>
                <input className="mt-1 w-32 rounded-md border border-slate-300 px-3 py-2" value={context} onChange={(e) => setContext(e.target.value)} />
              </label>
            )}
            <div className="flex gap-2">
              <button type="button" onClick={() => preview.mutate()} className="rounded-md bg-brand-600 px-4 py-2 font-medium text-white hover:bg-brand-700">
                Analyser
              </button>
              {user?.role === "student" && (
                <button type="button" onClick={() => submit.mutate()} className="rounded-md border border-brand-600 px-4 py-2 font-medium text-brand-700 hover:bg-brand-50">
                  Enregistrer ma réponse
                </button>
              )}
            </div>
            {saved && <p className="text-sm text-emerald-700">{saved}</p>}
            {(preview.error || submit.error) && <ErrorBox error={preview.error ?? submit.error} />}
          </div>
        </Card>

        <Card title="Analyse" actions={<Tag kind="rule" />}>
          {!res ? (
            <p className="text-sm text-slate-500">Lancez l'analyse pour voir le diagnostic ligne à ligne.</p>
          ) : (
            <div className="space-y-4 text-sm">
              <p className="text-base font-medium">
                {res.analysis.correct ? "✓ Réponse juste" : "✗ Réponse à revoir"}
                {res.analysis.expected_solution && <span className="ms-2 text-sm font-normal text-slate-500">solution : {res.analysis.expected_solution}</span>}
              </p>
              {res.analysis.message && <p className="text-amber-700">{res.analysis.message}</p>}
              <ol className="space-y-1 font-mono">
                {text
                  .split("\n")
                  .filter((s) => s.trim())
                  .map((line, i) => {
                    const bad = res.analysis.rupture_line === i;
                    return (
                      <li key={i} className={`flex justify-between gap-2 rounded px-2 py-0.5 ${bad ? "bg-rose-100 text-rose-800" : ""}`}>
                        <span>
                          <span className="me-2 text-xs text-slate-400">{i + 1}</span>
                          {pretty(line)}
                        </span>
                        <span className="text-xs text-slate-500">
                          {res.analysis.line_solutions[i]} {res.analysis.line_results?.[i] === false ? "✗" : "✓"}
                        </span>
                      </li>
                    );
                  })}
              </ol>
              {res.analysis.rupture_line !== null && (
                <p className="text-slate-600">
                  L'ensemble des solutions change à la ligne {res.analysis.rupture_line + 1} : cette ligne n'est pas équivalente à la précédente.
                </p>
              )}
              {res.misconception && (
                <div className="rounded-lg border border-rose-200 bg-rose-50/50 p-3">
                  <p className="font-medium">
                    Erreur type {res.misconception.code} : {res.misconception.label}
                  </p>
                  <p className="text-xs text-slate-600">Détecteur : {DETECTOR[res.analysis.detector ?? ""] ?? res.analysis.detector}.</p>
                  <p className="mt-1 text-xs text-slate-600">Cause probable : {res.misconception.likely_cause}</p>
                  <p className="mt-1 text-xs text-slate-600">Interventions du catalogue : {res.misconception.interventions.map((i) => `${i.code} ${i.label}`).join(" ; ")}</p>
                </div>
              )}
              {!res.analysis.correct && !res.misconception && !res.analysis.message && (
                <p className="text-xs text-slate-500">Erreur non reconnue par les détecteurs : c'est le cas où l'IA pourra proposer une hypothèse (statut « proposé »).</p>
              )}
              {res.evidence.length > 0 && (
                <div>
                  <p className="mb-1 text-xs text-slate-500">Preuves que produirait cette réponse :</p>
                  <div className="flex flex-wrap gap-1">
                    {res.evidence.map((v, i) => (
                      <Pill key={i} cls={v.polarity > 0 ? "bg-emerald-50 text-emerald-700 ring-emerald-200" : "bg-rose-50 text-rose-700 ring-rose-200"}>
                        {v.competency} {v.polarity > 0 ? "+" : "−"}
                        {v.weight}
                      </Pill>
                    ))}
                  </div>
                </div>
              )}
              <p className="text-xs text-slate-400">Moteur {res.engine}</p>
            </div>
          )}
          {user?.role !== "student" && (
            <div className="mt-5 space-y-3 border-t border-slate-100 pt-4">
              <div className="flex items-center justify-between gap-2">
                <p className="text-sm font-medium text-slate-800">Indices que verrait l'élève</p>
                <div className="flex gap-2">
                  {hints.length > 0 && (
                    <button type="button" className="text-xs text-slate-500 hover:underline" onClick={() => setHints([])}>
                      Recommencer
                    </button>
                  )}
                  <button type="button" onClick={() => hintPreview.mutate()} className="rounded-md border border-amber-500 px-3 py-1 text-sm text-amber-700 hover:bg-amber-50">
                    {hints.length ? "Indice suivant" : "Premier indice"}
                  </button>
                </div>
              </div>
              <p className="text-xs text-slate-500">Échelle du pack (hints.yaml) : relance, où et pourquoi (calculé par SymPy), la règle, un exemple semblable. Aperçu seulement : rien n'est enregistré.</p>
              {hintPreview.error && <ErrorBox error={hintPreview.error} />}
              {[...hints].reverse().map((h, i) => (
                <HintCard key={hints.length - i} h={h} />
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
