import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { HintCard } from "../components/HintCard";
import { Card, ErrorBox, Loading, NumberLineView } from "../components/ui";
import {
  api,
  isOffline,
  type AskReply,
  type HintOut,
  type LineCheck,
  type NextActivity,
  type NumberLine,
  type SandboxActivity,
  type SolutionOut,
  type SolutionState,
} from "../lib/api";
import { uuid } from "../lib/uuid";
import { ladderKey, lightLineCheck, lightVerdict } from "../offline/exercise";
import { LIGHT_ENGINE } from "../offline/light";
import { enqueue, getBundle, offlineHint, type OfflineActivity } from "../offline/sync";
import { t } from "../i18n";
import { Example } from "./ChapterSummaryPage";
import { LazyFigureBoard } from "../figures/lazy";
import type { StudentFigure } from "../figures/types";

const newAttempt = () => uuid();
const STATUS: Record<string, { icon: string; cls: string; title: string }> = {
  ok: { icon: "✓", cls: "text-emerald-600", get title() { return t("ex.line.ok"); } },
  wrong: { icon: "✗", cls: "text-rose-600", get title() { return t("ex.line.wrong"); } },
  unreadable: { icon: "?", cls: "text-amber-600", get title() { return t("ex.line.unreadable"); } },
  unchecked: { icon: "·", cls: "text-slate-300", get title() { return t("ex.line.unchecked"); } },
};

type Rephrased = { text: string; ai: boolean; reason?: string; validated?: boolean };

/** « M'exercer » côté élève : SymPy vérifie chaque ligne dès qu'elle est écrite ; en cas d'erreur, ou sur
 * demande, le tuteur propose des indices de plus en plus précis, sans jamais donner la solution.
 * Deux modes : après le cours (par défaut : préparation et entraînement, progression du chapitre) et après un
 * contrôle (`record` : le tuteur ne propose que les étapes du parcours centré sur les lacunes du contrôle). */
export default function Exercise({ start, record }: { start?: string; record?: string } = {}) {
  const qc = useQueryClient();
  const acts = useQuery({
    queryKey: ["sandbox-activities"],
    queryFn: () =>
      api<SandboxActivity[]>("/api/analysis/activities").catch(async (e) => {
        // Sans réseau : les exercices du chapitre téléchargé.
        const b = isOffline(e) ? await getBundle() : undefined;
        if (!b) throw e;
        return Object.values(b.activities).map((a) => ({ ...a, role: "", relation: "", worked_solution: [] }));
      }),
  });
  const next = useQuery({
    queryKey: ["next", record ?? "course"],
    queryFn: () => api<NextActivity>(record ? `/api/grades/me/${record}/next` : "/api/students/me/next"),
  });
  const [code, setCode] = useState("");
  const [lines, setLines] = useState<string[]>([""]);
  const [nl, setNl] = useState<NumberLine>({ bound: "", closed: false, side: "right" });
  const [context, setContext] = useState("");
  // Fenêtre « Figure » : la figure construite par l'élève (exercice de construction).
  const [figure, setFigure] = useState<StudentFigure>({ objects: [], log: [] });
  const [attempt, setAttempt] = useState(newAttempt);
  const [hints, setHints] = useState<HintOut[]>([]);
  const [rephrased, setRephrased] = useState<Record<string, Rephrased>>({});
  const [check, setCheck] = useState<LineCheck | null>(null);
  const [question, setQuestion] = useState("");
  const [answers, setAnswers] = useState<AskReply[]>([]);
  const [saved, setSaved] = useState<{ correct: boolean; helped: boolean; solution: boolean; offline?: boolean } | null>(null);
  // Exercice du chapitre téléchargé : sert dès que le réseau manque (correction provisoire, indices préparés).
  const [offAct, setOffAct] = useState<OfflineActivity | null>(null);
  // Signes de blocage (porte de sortie) : essais faux d'affilée sur la même ligne, temps sans nouvelle ligne juste.
  const [solState, setSolState] = useState<SolutionState | null>(null);
  const [solution, setSolution] = useState<SolutionOut | null>(null);
  const [confirmSol, setConfirmSol] = useState(false);
  const [tick, setTick] = useState(0);
  const block = useRef({ wrongLine: -1, wrongText: "", errors: 0, bestOk: 0, lastProgress: Date.now() });
  const inputs = useRef<(HTMLInputElement | null)[]>([]);
  const act = acts.data?.find((a) => a.code === code);
  // On ouvre directement l'exercice conseillé : l'élève n'a rien à choisir pour commencer.
  useEffect(() => {
    if (code || !acts.data || next.isLoading) return;
    const reco = start ?? next.data?.activity;
    setCode(reco && acts.data.some((a) => a.code === reco) ? reco : (acts.data[0]?.code ?? ""));
  }, [code, acts.data, next.isLoading, next.data]);

  const reset = () => {
    setLines([""]);
    setNl({ bound: "", closed: false, side: "right" });
    setContext("");
    setFigure({ objects: [], log: [] });
    setAttempt(newAttempt());
    setHints([]);
    setRephrased({});
    setCheck(null);
    setAnswers([]);
    setSolState(null);
    setSolution(null);
    setConfirmSol(false);
    block.current = { wrongLine: -1, wrongText: "", errors: 0, bestOk: 0, lastProgress: Date.now() };
  };
  useEffect(() => {
    reset();
    setSaved(null);
    void getBundle().then((b) => setOffAct((code && b?.activities[code]) || null));
  }, [code]);

  const work = () => ({
    activity: code,
    steps: lines.map((s) => s.trim()).filter(Boolean),
    number_line: nl.bound ? nl : null,
    context_answer: context ? Number(context) : null,
    ...(act?.figure ? { figure } : {}),
  });
  const signals = () => ({
    attempt_id: attempt,
    same_line_errors: block.current.errors,
    minutes_without_progress: (Date.now() - block.current.lastProgress) / 60000,
  });
  // Met à jour les signes de blocage à partir de la vérification ligne par ligne.
  const track = (c: LineCheck) => {
    const b = block.current;
    if (c.progress.ok > b.bestOk || c.solved) {
      b.bestOk = c.progress.ok;
      b.lastProgress = Date.now();
    }
    if (c.wrong_line === null) {
      b.wrongLine = -1;
      b.errors = 0;
    } else {
      const text = c.lines[c.wrong_line]?.text ?? "";
      if (c.wrong_line !== b.wrongLine) {
        b.wrongLine = c.wrong_line;
        b.errors = 1;
      } else if (text !== b.wrongText) b.errors += 1;
      b.wrongText = text;
    }
  };
  // Le temps passe aussi sans rien taper : on revérifie régulièrement l'accès à la solution.
  useEffect(() => {
    const timer = setInterval(() => setTick((x) => x + 1), 30000);
    return () => clearInterval(timer);
  }, []);

  // Vérification ligne par ligne, dès que l'élève écrit (petit délai pour ne pas vérifier chaque touche).
  const checkKey = JSON.stringify(work());
  useEffect(() => {
    const w = work();
    if (w.steps.length === 0 && !w.figure?.objects.length) {
      setCheck(null);
      return;
    }
    const timer = setTimeout(() => {
      api<LineCheck>("/api/tutor/check", { method: "POST", body: JSON.stringify({ ...w, ...signals() }) })
        .then((c) => {
          track(c);
          setCheck(c);
          if (c.solution) setSolState(c.solution);
        })
        .catch((e) => {
          if (!(isOffline(e) && offAct)) return setCheck(null);
          const c = lightLineCheck(offAct, w);
          track(c);
          setCheck(c);
        });
    }, 350);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [checkKey, tick]);

  const hint = useMutation({
    mutationFn: () =>
      api<HintOut>("/api/tutor/hints", { method: "POST", body: JSON.stringify({ ...work(), ...signals() }) }).catch(async (e) => {
        const w = work();
        const h = isOffline(e) && offAct ? await offlineHint(offAct, ladderKey(offAct, w), hints, attempt, w.steps) : null;
        if (!h) throw e;
        return h;
      }),
    onSuccess: (h) => {
      setHints((hs) => [...hs, h]);
      if (h.solution) setSolState(h.solution);
    },
  });
  const showSolution = useMutation({
    mutationFn: () => api<SolutionOut>("/api/tutor/solution", { method: "POST", body: JSON.stringify({ ...work(), ...signals() }) }),
    onSuccess: (r) => {
      setSolution(r);
      setConfirmSol(false);
      setSolState((x) => (x ? { ...x, shown: true } : x));
    },
  });
  // Question libre : l'orchestrateur reconnaît l'intention et répond par un indice, une vérification,
  // un passage du cours ou l'exercice suivant (jamais la solution).
  const ask = useMutation({
    mutationFn: (message: string) => api<AskReply>("/api/tutor/ask", { method: "POST", body: JSON.stringify({ ...work(), attempt_id: attempt, message, ...(record ? { record } : {}) }) }),
    onSuccess: (r) => {
      setQuestion("");
      if (r.hint) setHints((hs) => [...hs, { ...r.hint!, text: r.text }]);
      else setAnswers((as) => [...as, r]);
    },
  });
  const rephrase = useMutation({
    mutationFn: (id: string) =>
      api<Rephrased & { rephrased: boolean; provenance?: { validated_by_teacher?: boolean } }>(`/api/tutor/hints/${id}/rephrase`, { method: "POST" }),
    onSuccess: (r, id) =>
      setRephrased((x) => ({ ...x, [id]: { text: r.text, ai: r.rephrased, reason: r.reason, validated: !!r.provenance?.validated_by_teacher } })),
  });
  const submit = useMutation({
    mutationFn: async (): Promise<{ correct: boolean; offline: boolean }> => {
      const body = { ...work(), attempt_id: attempt };
      try {
        const r = await api<{ created_event: string; events: { id: string; analysis: { correct: boolean } | null }[] }>(
          "/api/students/me/attempts",
          { method: "POST", body: JSON.stringify(body) },
        );
        return { correct: !!r.events.find((e) => e.id === r.created_event)?.analysis?.correct, offline: false };
      } catch (e) {
        if (!isOffline(e) || !offAct) throw e;
        // Sans réseau : la réponse attend dans la file d'envoi, avec la correction provisoire du moteur léger.
        const v = lightVerdict(offAct, body);
        const correct = v.status === "correct" && !v.missing;
        await enqueue("events", {
          ...body, offline: { correct: v.status === "unknown" ? null : correct, misconception: v.misconception, engine: LIGHT_ENGINE },
        });
        return { correct, offline: true };
      }
    },
    onSuccess: (r) => {
      setSaved({ correct: r.correct, helped: hints.some((h) => h.level > 0), solution: !!solution, offline: r.offline });
      reset();
      void qc.invalidateQueries({ queryKey: ["student"] });
      void qc.invalidateQueries({ queryKey: ["progress"] });
      void qc.invalidateQueries({ queryKey: ["next"] });
      if (record) void qc.invalidateQueries({ queryKey: ["grades"] });
    },
  });

  if (acts.isLoading) return <Loading />;
  if (acts.error) return <ErrorBox error={acts.error} />;

  const status = (i: number) => (check && lines[i]?.trim() ? check.lines[lines.slice(0, i).filter((s) => s.trim()).length]?.status : undefined);
  const setLine = (i: number, v: string) => setLines((ls) => ls.map((l, j) => (j === i ? v : l)));
  const onKey = (i: number, e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") {
      e.preventDefault();
      if (!lines[i].trim()) return;
      setLines((ls) => [...ls.slice(0, i + 1), "", ...ls.slice(i + 1)]);
      setTimeout(() => inputs.current[i + 1]?.focus(), 0);
    } else if (e.key === "Backspace" && !lines[i] && lines.length > 1) {
      e.preventDefault();
      setLines((ls) => ls.filter((_, j) => j !== i));
      setTimeout(() => inputs.current[Math.max(0, i - 1)]?.focus(), 0);
    }
  };
  const lastHint = hints[hints.length - 1];
  const attemptInfo = lastHint?.attempt;
  const askLabel = hints.length === 0 ? t("ex.hint.first") : lastHint?.exhausted ? t("ex.hint.again") : t("ex.hint.more");

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">{t("nav.practice")}</h1>
        <p className="mb-1"><span className={`rounded-full px-2 py-0.5 text-xs font-medium ring-1 ${record ? "bg-rose-50 text-rose-700 ring-rose-200" : "bg-emerald-50 text-emerald-800 ring-emerald-200"}`}>{record ? t("mode.afterTest") : t("mode.afterCourse")}</span></p>
        <p className="text-sm text-slate-500">
          {act?.figure ? t("fig.intro") : t("ex.intro")}
        </p>
      </div>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
        <Card title={t("ex.myExercise")}>
          <div className="space-y-4 text-sm">
            {next.data && (
              <div className="rounded-md border border-brand-100 bg-brand-50 p-3">
                {next.data.kind === "capsule" && next.data.capsule ? (
                  <>
                    <p className="font-medium text-slate-800">{t("ex.capsuleForYou", { title: next.data.title })}</p>
                    <p className="mt-1 text-xs text-slate-600">{next.data.why}</p>
                    <Link to={`/moi/capsules/${next.data.capsule}`} className="mt-2 inline-block rounded-md bg-brand-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-brand-700">
                      {t("ex.openCapsule")}
                    </Link>
                  </>
                ) : next.data.activity ? (
                  <>
                    <p className="font-medium text-slate-800">
                      {next.data.activity === code ? t("ex.suggested") : t("ex.suggestedOther", { title: next.data.title || next.data.activity })}
                      {next.data.activity !== code && (
                        <button type="button" onClick={() => setCode(next.data!.activity!)} className="ms-2 text-xs text-brand-700 hover:underline">
                          {t("ex.backToSuggested")}
                        </button>
                      )}
                    </p>
                    <p className="mt-1 text-xs text-slate-600">{next.data.why}</p>
                  </>
                ) : (
                  <p className="text-slate-700">{next.data.why}</p>
                )}
              </div>
            )}
            <label className="block">
              <span className="text-slate-600">{t("ex.chooseOther")}</span>
              <select className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2" value={code} onChange={(e) => setCode(e.target.value)}>
                {acts.data!.map((a) => (
                  <option key={a.code} value={a.code}>
                    {a.title || a.code}
                  </option>
                ))}
              </select>
            </label>
            {act && <p dir="auto" className="rounded-md bg-slate-50 p-3 text-base text-slate-800">{act.statement}</p>}

            {act?.figure ? (
              <LazyFigureBoard key={`${code}-${attempt}`} figure={act.figure} onChange={setFigure} />
            ) : (
            <div>
              <span className="text-slate-600">{t("ex.myWork")}</span>
              <ol className="mt-1 space-y-1">
                {lines.map((l, i) => {
                  const st = status(i);
                  const s = st ? STATUS[st] : null;
                  return (
                    <li key={i} className="flex items-center gap-2">
                      <span className="w-5 text-end text-xs text-slate-400">{i + 1}</span>
                      <input
                        ref={(el) => {
                          inputs.current[i] = el;
                        }}
                        value={l}
                        onChange={(e) => setLine(i, e.target.value)}
                        onKeyDown={(e) => onKey(i, e)}
                        dir="ltr"
                        placeholder={i === 0 ? t("ex.firstLine") : ""}
                        className={`flex-1 rounded-md border px-3 py-1.5 font-mono ${st === "wrong" ? "border-rose-300 bg-rose-50" : "border-slate-300"}`}
                      />
                      <span className={`w-5 text-center text-base font-semibold ${s?.cls ?? ""}`} title={s?.title}>
                        {s?.icon ?? ""}
                      </span>
                    </li>
                  );
                })}
              </ol>
              <span className="text-xs text-slate-400">{t("ex.symbols")}</span>
            </div>
            )}

            {act?.has_number_line && (
              <fieldset className="rounded-md border border-slate-200 p-3">
                <legend className="px-1 text-slate-600">{t("ex.numberLine")}</legend>
                <div className="flex flex-wrap items-center gap-3">
                  <label>
                    {t("ex.bound")} <input dir="ltr" className="ms-1 w-20 rounded border border-slate-300 px-2 py-1" value={nl.bound} onChange={(e) => setNl({ ...nl, bound: e.target.value })} />
                  </label>
                  <label className="flex items-center gap-1">
                    <input type="checkbox" checked={nl.closed} onChange={(e) => setNl({ ...nl, closed: e.target.checked })} /> {t("ex.boundIncluded")}
                  </label>
                  <select className="rounded border border-slate-300 px-2 py-1" value={nl.side} onChange={(e) => setNl({ ...nl, side: e.target.value as NumberLine["side"] })}>
                    <option value="right">{t("ex.solutionsRight")}</option>
                    <option value="left">{t("ex.solutionsLeft")}</option>
                  </select>
                  {nl.bound && <NumberLineView nl={nl} />}
                </div>
              </fieldset>
            )}
            {act?.has_context && (
              <label className="block">
                <span className="text-slate-600">{t("ex.contextAnswer")}</span>
                <input className="mt-1 w-32 rounded-md border border-slate-300 px-3 py-2" value={context} onChange={(e) => setContext(e.target.value)} />
              </label>
            )}

            {check && (
              <div className={`flex items-start justify-between gap-3 rounded-md px-3 py-2 ${check.solved ? "bg-emerald-50 text-emerald-800" : check.situation === "stuck" ? "bg-slate-50 text-slate-700" : "bg-amber-50 text-amber-900"}`}>
                <p>{check.message}</p>
                {check.progress.total > 0 && check.progress.text && (
                  <span className="shrink-0 rounded-full bg-white/70 px-2 py-0.5 text-xs font-medium text-emerald-700 ring-1 ring-emerald-200">
                    {check.progress.text}
                  </span>
                )}
              </div>
            )}
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => hint.mutate()}
                disabled={hint.isPending || check?.solved}
                className={`rounded-md px-4 py-2 font-medium ${check && !check.solved && check.situation !== "stuck" ? "bg-amber-500 text-white hover:bg-amber-600" : "border border-amber-500 text-amber-700 hover:bg-amber-50"} disabled:opacity-40`}
              >
                {askLabel}
              </button>
              <button
                type="button"
                onClick={() => submit.mutate()}
                disabled={submit.isPending || (work().steps.length === 0 && !figure.objects.length)}
                className="rounded-md bg-brand-600 px-4 py-2 font-medium text-white hover:bg-brand-700 disabled:opacity-40"
              >
                {t("ex.save")}
              </button>
            </div>
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (question.trim()) ask.mutate(question.trim());
              }}
            >
              <input
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                maxLength={500}
                placeholder={t("ex.askPlaceholder")}
                className="flex-1 rounded-md border border-slate-300 px-3 py-1.5"
              />
              <button type="submit" disabled={ask.isPending || !question.trim()} className="rounded-md border border-slate-300 px-3 py-1.5 text-slate-700 hover:bg-slate-50 disabled:opacity-40">
                {t("ex.ask")}
              </button>
            </form>
            {saved && (
              <p className={saved.correct ? "text-emerald-700" : "text-slate-700"}>
                {saved.offline
                  ? t(saved.correct ? "offline.saved.correct" : "offline.saved.pending")
                  : saved.solution
                  ? t("ex.saved.solution")
                  : saved.correct
                    ? saved.helped
                      ? t("ex.saved.helped")
                      : t("ex.saved.alone")
                    : t("ex.saved.wrong")}
              </p>
            )}
            {(hint.error || submit.error || ask.error) && <ErrorBox error={hint.error ?? submit.error ?? ask.error} />}
          </div>
        </Card>

        <Card title={t("ex.tutorHints")}>
          {answers.length > 0 && (
            <div className="mb-3 space-y-2">
              {[...answers].reverse().map((a, i) => (
                <div key={answers.length - i} className={`rounded-lg border border-slate-200 bg-white p-3 text-sm ${i > 0 ? "opacity-70" : ""}`}>
                  <p dir="auto" className="text-slate-800">{a.text}</p>
                  {a.sources.map((src) => (
                    <blockquote key={`${src.resource}#${src.anchor}`} className="mt-2 border-s-2 border-slate-200 ps-2 text-xs text-slate-600">
                      <p className="font-medium text-slate-700">§ {src.title}</p>
                      <p className="whitespace-pre-line">{src.text}</p>
                    </blockquote>
                  ))}
                  {a.next?.activity && a.next.activity !== code && (
                    <button type="button" onClick={() => setCode(a.next!.activity!)} className="mt-2 text-xs text-brand-700 hover:underline">
                      {t("ex.doThis")}
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
          {hints.length === 0 && answers.length === 0 ? (
            <p className="text-sm text-slate-500">
              {t("ex.noHint")}
            </p>
          ) : (
            <div className="space-y-3">
              {[...hints].reverse().map((h, i) => (
                <div key={hints.length - i} className={i > 0 ? "opacity-70" : ""}>
                  <HintCard
                    h={h}
                    rephrased={h.id ? rephrased[h.id] : null}
                    rephrasing={rephrase.isPending && rephrase.variables === h.id}
                    onRephrase={h.id ? () => rephrase.mutate(h.id!) : undefined}
                  />
                </div>
              ))}
            </div>
          )}
          {solState?.available && !solution && (
            <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm">
              {!confirmSol ? (
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-slate-700">{solState.reason ?? t("ex.triedHard")} {t("ex.canSeeSolution")}</p>
                  <button type="button" onClick={() => setConfirmSol(true)} className="rounded-md border border-slate-400 px-3 py-1.5 text-slate-700 hover:bg-white">
                    {t("ex.seeSolution")}
                  </button>
                </div>
              ) : (
                <div className="space-y-2">
                  <p className="text-slate-700">
                    {t("ex.solutionWarning")}
                  </p>
                  <div className="flex gap-2">
                    <button type="button" onClick={() => showSolution.mutate()} disabled={showSolution.isPending} className="rounded-md bg-slate-700 px-3 py-1.5 text-white hover:bg-slate-800">
                      {t("ex.showSolution")}
                    </button>
                    <button type="button" onClick={() => setConfirmSol(false)} className="rounded-md border border-slate-300 px-3 py-1.5 text-slate-700 hover:bg-white">
                      {t("ex.keepTrying")}
                    </button>
                  </div>
                </div>
              )}
              {showSolution.error && <ErrorBox error={showSolution.error} />}
            </div>
          )}
          {solution && (
            <div className="mt-4 space-y-3">
              <div className="rounded-lg border border-slate-300 bg-white p-3 text-sm">
                <p className="mb-2 font-medium text-slate-800">{t("ex.yourSolution")}</p>
                <p className="mb-2 text-slate-600">{solution.message}</p>
                <Example
                  ex={{
                    title: "",
                    statement: solution.solution.statement,
                    lines: solution.solution.lines,
                    solution: solution.solution.solution,
                    number_line: solution.solution.number_line,
                    conclusion: solution.solution.context_answer !== null ? t("ex.contextConclusion", { answer: solution.solution.context_answer }) : null,
                    check: solution.solution.check,
                    figure: solution.solution.figure,
                    verified_by: solution.solution.verified_by,
                  }}
                />
              </div>
              {solution.twin && (
                <div className="rounded-lg border border-brand-200 bg-brand-50 p-3 text-sm">
                  <p className="font-medium text-brand-900">{t("ex.yourTurn")}</p>
                  <p dir="auto" className="mt-1 text-slate-700">{solution.twin.statement}</p>
                  <button type="button" onClick={() => setCode(solution.twin!.code)} className="mt-2 rounded-md bg-brand-600 px-3 py-1.5 font-medium text-white hover:bg-brand-700">
                    {t("ex.doThis")}
                  </button>
                </div>
              )}
            </div>
          )}
          {attemptInfo && attemptInfo.count > 0 && (
            <p className="mt-4 border-t border-slate-100 pt-3 text-xs text-slate-500">
              {t("ex.hintsCount", { count: attemptInfo.count })}
            </p>
          )}
        </Card>
      </div>
    </div>
  );
}
