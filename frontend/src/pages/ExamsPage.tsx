import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Card, ErrorBox, Loading, Pill } from "../components/ui";
import { t } from "../i18n";
import { api } from "../lib/api";

/** « Préparer le Brevet / le Bac » (lot S10) : annales du pays, communes à tous les élèves du niveau d'examen.
 * Entraînement guidé (méthode, indices, corrigé, erreurs fréquentes) ou examen blanc chronométré. */

export type MyExams = { exams: { code: string; label: string; level: string }[] };
export const myExamsKey = ["exams", "me"];

/** Libellé du menu : « Préparer le Brevet », « Préparer le Bac »… */
export function examNavLabel(exams: MyExams["exams"]): string | null {
  if (!exams.length) return null;
  const known = ["brevet", "bac", "bac-anticipe"];
  const e = exams[0];
  return known.includes(e.code) ? t(`exams.nav.${e.code}`) : t("exams.nav.other", { label: e.label });
}

type AttemptSummary = { id: string; mode: "practice" | "mock"; submitted: boolean; score: number | null; deadline: string | null };
type PaperSummary = {
  id: string; title: string; exam: string; subject: string; subject_label: string; year: number; session: string | null;
  duration_min: number; points: number; last: AttemptSummary | null;
};
type Library = { exams: { code: string; label: string; level: string; subjects: { code: string; label: string }[] }[]; papers: PaperSummary[] };

type Work = { answer?: string; result?: "correct" | "incorrect" | "unreadable" | "open"; feedback?: string | null; help?: number; self_points?: number };
type Question = {
  id: string; number: string; exercise: string | null; statement: string; points: number | null;
  answer_kind: "value" | "expression" | "open"; skills: string[]; help_total: number; work: Work;
  correction?: { expected: string | null; solution: string[]; criteria: string[]; tips: string[]; method: string };
};
type AttemptOut = {
  attempt: AttemptSummary & { score_on_scale: number | null; scale_max: number | null };
  paper: PaperSummary; questions: Question[];
};
type Rung = { kind: "method" | "hint" | "solution"; text?: string; steps?: string[]; expected?: string | null; tips?: string[]; criteria?: string[] };
type Similar = { paper_title: string; number: string; statement: string; method: string };
type HelpOut = { level: number; total: number; rung: Rung; done: boolean; similar?: Similar[] };

export function ExamsPage() {
  const nav = useNavigate();
  const q = useQuery({ queryKey: ["exams", "library"], queryFn: () => api<Library>("/api/exams/library") });
  const [subject, setSubject] = useState("");
  const start = useMutation({
    mutationFn: ({ paper, mode }: { paper: string; mode: "practice" | "mock" }) =>
      api<AttemptOut>(`/api/exams/library/${paper}/attempts`, { method: "POST", body: JSON.stringify({ mode }) }),
    onSuccess: (a) => nav(`/moi/examens/travail/${a.attempt.id}`),
  });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const lib = q.data!;
  const title = examNavLabel(lib.exams) ?? t("exams.title");
  const subjects = lib.exams.flatMap((e) => e.subjects).filter((s, i, all) => all.findIndex((x) => x.code === s.code) === i)
    .filter((s) => lib.papers.some((p) => p.subject === s.code));
  const papers = lib.papers.filter((p) => !subject || p.subject === subject);
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">{title}</h1>
        <p className="text-sm text-slate-500">{t("exams.intro")}</p>
      </div>
      {subjects.length > 1 && (
        <div className="flex flex-wrap gap-2 text-sm">
          {[{ code: "", label: t("exams.allSubjects") }, ...subjects].map((s) => (
            <button key={s.code} type="button" onClick={() => setSubject(s.code)}
              className={`rounded-full px-3 py-1 ${subject === s.code ? "bg-brand-600 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"}`}>
              {s.label}
            </button>
          ))}
        </div>
      )}
      {start.error && <ErrorBox error={start.error} />}
      {papers.length === 0 ? (
        <Card><p className="text-sm text-slate-500">{t("exams.empty")}</p></Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {papers.map((p) => (
            <Card key={p.id}>
              <div className="space-y-3">
                <div>
                  <div className="text-xs font-medium uppercase tracking-wide text-brand-700">{p.subject_label} · {p.year}</div>
                  <h2 className="font-semibold text-slate-900">{p.title}</h2>
                  <p className="text-xs text-slate-500">
                    {t("exams.duration", { min: p.duration_min })} · {t("exams.points", { points: p.points })}
                  </p>
                </div>
                {p.last && (
                  <p className="text-xs text-slate-600">
                    {p.last.mode === "mock" ? t("exams.lastMock") : t("exams.lastPractice")}
                    {p.last.score !== null && ` · ${t("exams.scoreShort", { score: p.last.score, points: p.points })}`}
                  </p>
                )}
                <div className="flex flex-wrap gap-2">
                  <button type="button" disabled={start.isPending}
                    className="rounded-md bg-brand-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50"
                    onClick={() => start.mutate({ paper: p.id, mode: "practice" })}>
                    {t("exams.practice")}
                  </button>
                  <button type="button" disabled={start.isPending}
                    className="rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                    onClick={() => start.mutate({ paper: p.id, mode: "mock" })}>
                    {t("exams.mock", { min: p.duration_min })}
                  </button>
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

function useCountdown(deadline: string | null) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!deadline) return;
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [deadline]);
  if (!deadline) return null;
  return Math.max(0, Math.floor((new Date(deadline).getTime() - now) / 1000));
}

function clock(s: number) {
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return `${h > 0 ? `${h}:` : ""}${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
}

export function ExamAttemptPage() {
  const { attemptId } = useParams();
  const qc = useQueryClient();
  const key = ["exams", "attempt", attemptId];
  const q = useQuery({ queryKey: key, queryFn: () => api<AttemptOut>(`/api/exams/attempts/${attemptId}`) });
  const submit = useMutation({
    mutationFn: () => api<AttemptOut>(`/api/exams/attempts/${attemptId}/submit`, { method: "POST" }),
    onSuccess: (d) => {
      qc.setQueryData(key, d);
      qc.invalidateQueries({ queryKey: ["exams", "library"] });
      window.scrollTo({ top: 0 });
    },
  });
  const left = useCountdown(q.data && q.data.attempt.mode === "mock" && !q.data.attempt.submitted ? q.data.attempt.deadline : null);
  const [confirm, setConfirm] = useState(false);
  useEffect(() => {
    if (left === 0 && !submit.isPending && !submit.isSuccess) submit.mutate();
  }, [left]); // eslint-disable-line react-hooks/exhaustive-deps
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const d = q.data!;
  const mock = d.attempt.mode === "mock";
  const running = mock && !d.attempt.submitted;
  return (
    <div className="space-y-5">
      <Link to="/moi/examens" className="text-sm text-brand-700 hover:underline">{t("common.backTo", { label: t("exams.library") })}</Link>
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <h1 className="text-xl font-semibold text-slate-900">{d.paper.title}</h1>
          <p className="text-sm text-slate-500">{mock ? t("exams.mockIntro", { min: d.paper.duration_min }) : t("exams.practiceIntro")}</p>
        </div>
        {running && left !== null && (
          <div className={`rounded-lg px-4 py-2 text-center font-mono text-lg font-semibold ${left < 300 ? "bg-red-50 text-red-700" : "bg-slate-100 text-slate-800"}`}
            role="timer" aria-label={t("exams.timeLeft")}>
            {clock(left)}
          </div>
        )}
      </div>
      {d.attempt.submitted && mock && (
        <Card>
          <div className="space-y-1">
            <p className="text-lg font-semibold text-slate-900">
              {t("exams.score", { score: d.attempt.score ?? 0, points: d.paper.points })}
              {d.attempt.score_on_scale !== null && d.attempt.scale_max && (
                <span className="ms-2 text-slate-500">({t("exams.onScale", { note: d.attempt.score_on_scale, max: d.attempt.scale_max })})</span>
              )}
            </p>
            <p className="text-sm text-slate-600">{t("exams.selfIntro")}</p>
          </div>
        </Card>
      )}
      <QuestionList d={d} attemptId={attemptId!} />
      {running && (
        <div className="sticky bottom-3 flex justify-end">
          {confirm ? (
            <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white p-2 shadow">
              <span className="text-sm text-slate-700">{t("exams.confirmSubmit")}</span>
              <button type="button" className="rounded-md bg-brand-600 px-3 py-1.5 text-sm text-white" onClick={() => submit.mutate()}>{t("exams.submit")}</button>
              <button type="button" className="rounded-md border px-3 py-1.5 text-sm" onClick={() => setConfirm(false)}>{t("common.cancel")}</button>
            </div>
          ) : (
            <button type="button" className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white shadow hover:bg-brand-700" onClick={() => setConfirm(true)}>
              {t("exams.submit")}
            </button>
          )}
        </div>
      )}
      {submit.error && <ErrorBox error={submit.error} />}
    </div>
  );
}

function QuestionList({ d, attemptId }: { d: AttemptOut; attemptId: string }) {
  return (
    <div className="space-y-4">
      {d.questions.map((qn, i) => {
        const prev = d.questions[i - 1];
        const showExercise = qn.exercise && qn.exercise !== prev?.exercise;
        return (
          <Fragment key={qn.id}>
            {showExercise && (
              <div className="whitespace-pre-line rounded-lg bg-slate-50 p-3 text-sm text-slate-800 ring-1 ring-slate-200">{qn.exercise}</div>
            )}
            <QuestionCard q={qn} d={d} attemptId={attemptId} />
          </Fragment>
        );
      })}
    </div>
  );
}

function QuestionCard({ q, d, attemptId }: { q: Question; d: AttemptOut; attemptId: string }) {
  const qc = useQueryClient();
  const base = `/api/exams/attempts/${attemptId}/questions/${q.id}`;
  const mock = d.attempt.mode === "mock";
  const done = d.attempt.submitted;
  const [text, setText] = useState(q.work.answer ?? "");
  const [result, setResult] = useState<{ result?: string; feedback?: string | null; saved?: boolean } | null>(
    !mock && q.work.result ? { result: q.work.result, feedback: q.work.feedback } : null);
  const [rungs, setRungs] = useState<HelpOut[]>([]);
  const [similar, setSimilar] = useState<Similar[]>([]);
  const [selfPts, setSelfPts] = useState(String(q.work.self_points ?? ""));
  const answer = useMutation({
    mutationFn: () => api<{ saved: boolean; result?: string; feedback?: string | null }>(`${base}/answer`, { method: "POST", body: JSON.stringify({ answer: text }) }),
    onSuccess: setResult,
  });
  const help = useMutation({
    mutationFn: () => api<HelpOut>(`${base}/help`, { method: "POST" }),
    onSuccess: (h) => {
      setRungs((r) => (r.some((x) => x.level === h.level) ? r : [...r, h]));
      if (h.similar?.length) setSimilar(h.similar);
    },
  });
  const self = useMutation({
    mutationFn: () => api<AttemptOut>(`${base}/self`, { method: "POST", body: JSON.stringify({ points: Number(selfPts.replace(",", ".")) || 0 }) }),
    onSuccess: (data) => qc.setQueryData(["exams", "attempt", attemptId], data),
  });
  const helpUsed = Math.max(q.work.help ?? 0, rungs.at(-1)?.level ?? 0);
  const finished = helpUsed >= q.help_total;
  const resultCls = result?.result === "correct" ? "bg-emerald-50 text-emerald-800" : result?.result === "incorrect" ? "bg-red-50 text-red-800" : "bg-slate-50 text-slate-700";
  const Input = q.answer_kind === "open" ? "textarea" : "input";
  const correction = done ? q.correction : undefined;
  const auto = done && q.answer_kind !== "open" ? q.work.result === "correct" : null;
  return (
    <Card>
      <div className="space-y-3">
        <div className="flex flex-wrap items-baseline gap-2">
          <span className="rounded bg-brand-50 px-2 py-0.5 text-sm font-semibold text-brand-800">{q.number}</span>
          <p className="min-w-0 flex-1 text-slate-900">{q.statement}</p>
          {q.points !== null && <Pill>{t("exams.pts", { points: q.points })}</Pill>}
        </div>
        {!done ? (
          <div className="flex flex-wrap items-start gap-2">
            <Input value={text} onChange={(e: { target: { value: string } }) => setText(e.target.value)}
              rows={q.answer_kind === "open" ? 4 : undefined}
              placeholder={q.answer_kind === "open" ? t("exams.placeholderOpen") : t("exams.placeholderValue")}
              className="min-w-0 flex-1 rounded-md border border-slate-300 px-3 py-2 text-sm" aria-label={t("exams.answerFor", { number: q.number })} />
            <button type="button" disabled={!text.trim() || answer.isPending}
              className="rounded-md bg-brand-600 px-3 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50"
              onClick={() => answer.mutate()}>
              {mock || q.answer_kind === "open" ? t("exams.save") : t("exams.check")}
            </button>
          </div>
        ) : (
          q.work.answer ? <p className="whitespace-pre-line rounded-md bg-slate-50 px-3 py-2 text-sm text-slate-800"><span className="text-slate-500">{t("exams.yourAnswer")} </span>{q.work.answer}</p>
            : <p className="text-sm italic text-slate-500">{t("exams.noAnswer")}</p>
        )}
        {answer.error && <ErrorBox error={answer.error} />}
        {result && !done && (
          <p className={`rounded-md px-3 py-2 text-sm ${resultCls}`}>
            {result.saved && mock ? t("exams.saved") : t(`exams.result.${result.result ?? "open"}`)}
            {result.feedback && <span className="mt-1 block">{result.feedback}</span>}
          </p>
        )}
        {!mock && (
          <div className="space-y-2">
            {rungs.map((h) => <RungView key={h.level} h={h} />)}
            {!finished && (
              <button type="button" disabled={help.isPending} onClick={() => help.mutate()}
                className="rounded-md border border-amber-300 bg-amber-50 px-3 py-1.5 text-sm text-amber-900 hover:bg-amber-100 disabled:opacity-50">
                {helpUsed === 0 ? t("exams.helpMethod") : helpUsed === q.help_total - 1 ? t("exams.helpSolution") : t("exams.helpNext")}
                <span className="ms-1 text-amber-700">({helpUsed}/{q.help_total})</span>
              </button>
            )}
            {help.error && <ErrorBox error={help.error} />}
            {similar.length > 0 && (
              <div className="rounded-md bg-sky-50 p-3 text-sm text-sky-900">
                <p className="font-medium">{t("exams.similar")}</p>
                <ul className="mt-1 list-disc space-y-1 ps-5">
                  {similar.map((s) => <li key={s.paper_title + s.number}>{s.statement} <span className="text-sky-700">— {s.paper_title}, {s.number}</span></li>)}
                </ul>
              </div>
            )}
          </div>
        )}
        {correction && (
          <div className="space-y-2 rounded-md border border-emerald-200 bg-emerald-50/50 p-3 text-sm">
            {auto !== null && <p className={auto ? "font-medium text-emerald-800" : "font-medium text-red-700"}>{auto ? t("exams.result.correct") : t("exams.result.incorrect")}</p>}
            {q.work.feedback && !auto && <p className="text-red-800">{q.work.feedback}</p>}
            <p className="font-medium text-slate-800">{t("exams.correction")}</p>
            <ol className="list-decimal space-y-0.5 ps-5 text-slate-800">{correction.solution.map((s, i) => <li key={i}>{s}</li>)}</ol>
            {correction.criteria.length > 0 && (
              <div><p className="font-medium text-slate-800">{t("exams.criteria")}</p>
                <ul className="list-disc ps-5 text-slate-700">{correction.criteria.map((s, i) => <li key={i}>{s}</li>)}</ul></div>
            )}
            {correction.tips.length > 0 && <p className="text-slate-700">💡 {correction.tips.join(" ")}</p>}
            {q.answer_kind === "open" && q.points !== null && (
              <div className="flex flex-wrap items-center gap-2 pt-1">
                <label className="text-slate-700" htmlFor={`self-${q.id}`}>{t("exams.selfLabel", { points: q.points })}</label>
                <input id={`self-${q.id}`} inputMode="decimal" value={selfPts} onChange={(e) => setSelfPts(e.target.value)} className="w-20 rounded-md border border-slate-300 px-2 py-1" />
                <button type="button" className="rounded-md border border-slate-300 bg-white px-3 py-1 hover:bg-slate-50" onClick={() => self.mutate()} disabled={self.isPending}>{t("exams.selfSave")}</button>
                {q.work.self_points !== undefined && <span className="text-slate-500">{t("exams.selfDone", { points: q.work.self_points })}</span>}
              </div>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}

function RungView({ h }: { h: HelpOut }) {
  const r = h.rung;
  if (r.kind === "solution") {
    return (
      <div className="space-y-1 rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-950">
        <p className="font-medium">{t("exams.correction")}</p>
        <ol className="list-decimal space-y-0.5 ps-5">{(r.steps ?? []).map((s, i) => <li key={i}>{s}</li>)}</ol>
        {r.tips && r.tips.length > 0 && <p>💡 {r.tips.join(" ")}</p>}
      </div>
    );
  }
  return (
    <div className={`rounded-md p-3 text-sm ${r.kind === "method" ? "bg-violet-50 text-violet-950" : "bg-amber-50 text-amber-950"}`}>
      <span className="font-medium">{r.kind === "method" ? t("exams.method") : t("exams.hint", { n: h.level - 1 })} </span>{r.text}
    </div>
  );
}

/** Pour le menu : examens de l'élève (vide hors niveau d'examen). */
export function useMyExams(enabled: boolean) {
  const q = useQuery({ queryKey: myExamsKey, queryFn: () => api<MyExams>("/api/exams/me"), enabled, staleTime: 5 * 60_000 });
  return useMemo(() => q.data?.exams ?? [], [q.data]);
}

