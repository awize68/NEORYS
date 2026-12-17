import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Card, ErrorBox, Loading, Pill } from "../components/ui";
import { t } from "../i18n";
import { api } from "../lib/api";

/** Annales d'examens côté enseignant (lot S10) : importer un sujet officiel, le faire préparer par l'IA, relire
 * chaque question, vérifier la licence, publier pour tous les élèves du niveau d'examen du pays. */

type Catalog = {
  pack: string; remote_ai_allowed: boolean;
  exams: { code: string; label: string; level: string; subjects: { code: string; label: string; duration_min: number; points: number }[] }[];
  sources: { code: string; label: string; publisher: string; url: string | null; domains: string[]; exams: string[]; licence: string; reuse: string }[];
};
type Paper = {
  id: string; title: string; exam: string; subject: string; subject_label: string; year: number; session: string | null;
  status: string; source: string; source_url: string | null; licence: string; licence_checked: boolean; error: string | null;
  questions_total: number; questions_validated: number;
};
type Mistake = { answer: string; why: string; feedback: string };
type QuestionStaff = {
  id: string; number: string; exercise: string | null; statement: string; points: number | null;
  answer_kind: "value" | "expression" | "open"; expected: string | null; method: string; hints: string[]; solution: string[];
  mistakes: Mistake[]; tips: string[]; skills: string[]; criteria: string[]; validated: boolean;
  figure: Record<string, unknown> | null;
};
type PaperFull = Paper & { questions: QuestionStaff[] };

const STATUS_CLS: Record<string, string> = {
  imported: "bg-slate-100 text-slate-700 ring-slate-200", preparing: "bg-sky-50 text-sky-800 ring-sky-200",
  review: "bg-amber-50 text-amber-900 ring-amber-200", published: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  failed: "bg-red-50 text-red-800 ring-red-200", archived: "bg-slate-100 text-slate-500 ring-slate-200",
};
const field = "w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm";
const btn = "rounded-md bg-brand-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50";
const btn2 = "rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50 disabled:opacity-50";

export function ExamsAdmin() {
  const qc = useQueryClient();
  const cat = useQuery({ queryKey: ["exams", "catalog"], queryFn: () => api<Catalog>("/api/exams/catalog") });
  const papers = useQuery({
    queryKey: ["exams", "papers"], queryFn: () => api<Paper[]>("/api/exams/papers"),
    refetchInterval: (q) => (q.state.data?.some((p) => p.status === "preparing") ? 3000 : false),
  });
  const prepare = useMutation({
    mutationFn: (id: string) => api(`/api/exams/papers/${id}/prepare`, { method: "POST" }),
    onSettled: () => qc.invalidateQueries({ queryKey: ["exams", "papers"] }),
  });
  if (cat.isLoading || papers.isLoading) return <Loading />;
  if (cat.error) return <ErrorBox error={cat.error} />;
  const c = cat.data!;
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">{t("exams.admin.title")}</h1>
        <p className="text-sm text-slate-500">{t("exams.admin.intro")}</p>
      </div>
      {c.exams.length === 0 ? (
        <Card><p className="text-sm text-slate-600">{t("exams.admin.noExams")}</p></Card>
      ) : (
        <ImportForm c={c} />
      )}
      <Card title={t("exams.admin.library")}>
        {prepare.error && <ErrorBox error={prepare.error} />}
        {!papers.data?.length ? <p className="text-sm text-slate-500">{t("exams.admin.none")}</p> : (
          <ul className="divide-y divide-slate-100">
            {papers.data.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-3 py-2.5">
                <div className="min-w-0 flex-1">
                  <Link to={`/annales/${p.id}`} className="font-medium text-slate-900 hover:underline">{p.title}</Link>
                  <p className="text-xs text-slate-500">
                    {c.sources.find((s) => s.code === p.source)?.label ?? p.source}
                    {p.questions_total > 0 && ` · ${t("exams.admin.validatedCount", { n: p.questions_validated, total: p.questions_total })}`}
                  </p>
                  {p.error && <p className="text-xs text-red-700">{p.error}</p>}
                </div>
                <Pill cls={STATUS_CLS[p.status]}>{t(`exams.status.${p.status}`)}</Pill>
                {["imported", "failed", "review", "archived"].includes(p.status) && (
                  <button type="button" className={btn2} disabled={prepare.isPending} onClick={() => prepare.mutate(p.id)}>
                    {p.status === "review" || p.status === "archived" ? t("exams.admin.prepareAgain") : t("exams.admin.prepare")}
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function ImportForm({ c }: { c: Catalog }) {
  const qc = useQueryClient();
  const [exam, setExam] = useState(c.exams[0].code);
  const ex = c.exams.find((e) => e.code === exam)!;
  const [subject, setSubject] = useState(ex.subjects[0]?.code ?? "");
  const sources = c.sources.filter((s) => s.exams.includes(exam) && s.reuse !== "forbidden");
  const [source, setSource] = useState(sources[0]?.code ?? "");
  const [year, setYear] = useState(String(new Date().getFullYear()));
  const [session, setSession] = useState("");
  const [url, setUrl] = useState("");
  const [file, setFile] = useState<File | null>(null);
  useEffect(() => {
    setSubject(ex.subjects[0]?.code ?? "");
    setSource(sources[0]?.code ?? "");
  }, [exam]); // eslint-disable-line react-hooks/exhaustive-deps
  const src = c.sources.find((s) => s.code === source);
  const send = useMutation({
    mutationFn: () => {
      if (file) {
        const fd = new FormData();
        Object.entries({ exam, subject, year, source, session, source_url: url }).forEach(([k, v]) => v && fd.append(k, v));
        fd.append("file", file);
        return api<Paper>("/api/exams/papers", { method: "POST", body: fd });
      }
      return api<Paper>("/api/exams/papers/from-url", { method: "POST", body: JSON.stringify({ exam, subject, year: Number(year), source, session: session || null, url }) });
    },
    onSuccess: () => {
      setFile(null);
      setUrl("");
      setSession("");
      qc.invalidateQueries({ queryKey: ["exams", "papers"] });
    },
  });
  return (
    <Card title={t("exams.admin.import")}>
      <form className="grid gap-3 md:grid-cols-3" onSubmit={(e) => { e.preventDefault(); send.mutate(); }}>
        <label className="text-sm">{t("exams.admin.exam")}
          <select className={field} value={exam} onChange={(e) => setExam(e.target.value)}>
            {c.exams.map((e) => <option key={e.code} value={e.code}>{e.label}</option>)}
          </select>
        </label>
        <label className="text-sm">{t("exams.admin.subject")}
          <select className={field} value={subject} onChange={(e) => setSubject(e.target.value)}>
            {ex.subjects.map((s) => <option key={s.code} value={s.code}>{s.label}</option>)}
          </select>
        </label>
        <div className="grid grid-cols-2 gap-2">
          <label className="text-sm">{t("exams.admin.year")}
            <input className={field} inputMode="numeric" value={year} onChange={(e) => setYear(e.target.value)} />
          </label>
          <label className="text-sm">{t("exams.admin.session")}
            <input className={field} value={session} onChange={(e) => setSession(e.target.value)} placeholder={t("exams.admin.sessionHint")} />
          </label>
        </div>
        <label className="text-sm md:col-span-3">{t("exams.admin.source")}
          <select className={field} value={source} onChange={(e) => setSource(e.target.value)}>
            {sources.map((s) => <option key={s.code} value={s.code}>{s.label} — {s.publisher}</option>)}
          </select>
          {src && (
            <span className="mt-1 block text-xs text-slate-500">
              {t("exams.admin.licence")} : {src.licence}
              {src.url && <> · <a className="text-brand-700 underline" href={src.url} target="_blank" rel="noreferrer">{t("exams.admin.openSource")}</a></>}
            </span>
          )}
        </label>
        <label className="text-sm md:col-span-2">{t("exams.admin.url")}
          <input className={field} value={url} onChange={(e) => setUrl(e.target.value)} placeholder={src?.domains.length ? src.domains.map((d) => `https://${d}/…`).join(", ") : t("exams.admin.noDownload")} disabled={!src?.domains.length} />
        </label>
        <label className="text-sm">{t("exams.admin.file")}
          <input type="file" accept=".pdf,.docx,.pptx,.md" className="block w-full text-sm" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </label>
        <div className="md:col-span-3 flex items-center gap-3">
          <button type="submit" className={btn} disabled={send.isPending || (!file && !url) || !source}>{t("exams.admin.add")}</button>
          <span className="text-xs text-slate-500">{t("exams.admin.noScraping")}</span>
        </div>
        {send.error && <div className="md:col-span-3"><ErrorBox error={send.error} /></div>}
      </form>
    </Card>
  );
}

export function ExamPaperAdmin() {
  const { paperId } = useParams();
  const qc = useQueryClient();
  const key = ["exams", "paper", paperId];
  const q = useQuery({
    queryKey: key, queryFn: () => api<PaperFull>(`/api/exams/papers/${paperId}`),
    refetchInterval: (s) => (s.state.data?.status === "preparing" ? 3000 : false),
  });
  const edit = useMutation({
    mutationFn: (body: Record<string, unknown>) => api<PaperFull>(`/api/exams/papers/${paperId}`, { method: "PATCH", body: JSON.stringify(body) }),
    onSuccess: (d) => {
      qc.setQueryData(key, d);
      qc.invalidateQueries({ queryKey: ["exams", "papers"] });
    },
  });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const p = q.data!;
  const locked = p.status === "published";
  const allValid = p.questions.length > 0 && p.questions.every((x) => x.validated);
  return (
    <div className="space-y-5">
      <Link to="/annales" className="text-sm text-brand-700 hover:underline">{t("common.backTo", { label: t("exams.admin.title") })}</Link>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="min-w-0 flex-1 text-xl font-semibold text-slate-900">{p.title}</h1>
        <Pill cls={STATUS_CLS[p.status]}>{t(`exams.status.${p.status}`)}</Pill>
      </div>
      <Card>
        <div className="space-y-3 text-sm">
          <p className="text-slate-600">{t("exams.admin.licence")} : {p.licence}{p.source_url && <> · <a className="text-brand-700 underline" href={p.source_url} target="_blank" rel="noreferrer">{t("exams.admin.openSource")}</a></>}</p>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={p.licence_checked} disabled={locked || edit.isPending} onChange={(e) => edit.mutate({ licence_checked: e.target.checked })} />
            {t("exams.admin.licenceChecked")}
          </label>
          <div className="flex flex-wrap items-center gap-2">
            {locked ? (
              <button type="button" className={btn2} onClick={() => edit.mutate({ action: "unpublish" })}>{t("exams.admin.unpublish")}</button>
            ) : (
              <button type="button" className={btn} disabled={!allValid || !p.licence_checked || edit.isPending} onClick={() => edit.mutate({ action: "publish" })}>
                {t("exams.admin.publish")}
              </button>
            )}
            <span className="text-slate-500">{t("exams.admin.validatedCount", { n: p.questions_validated, total: p.questions_total })}</span>
          </div>
          {edit.error && <ErrorBox error={edit.error} />}
          {p.status === "preparing" && <p className="text-sky-800">{t("exams.admin.preparing")}</p>}
        </div>
      </Card>
      {p.questions.map((x) => <QuestionEditor key={x.id} paperId={p.id} q={x} locked={locked} />)}
    </div>
  );
}

const lines = (v: string) => v.split("\n").map((s) => s.trim()).filter(Boolean);

function QuestionEditor({ paperId, q, locked }: { paperId: string; q: QuestionStaff; locked: boolean }) {
  const qc = useQueryClient();
  const [f, setF] = useState(() => ({
    statement: q.statement, points: q.points === null ? "" : String(q.points), answer_kind: q.answer_kind, expected: q.expected ?? "",
    method: q.method, hints: q.hints.join("\n"), solution: q.solution.join("\n"), tips: q.tips.join("\n"), criteria: q.criteria.join("\n"),
    mistakes: q.mistakes.map((m) => [m.answer, m.feedback].join(" | ")).join("\n"),
    figure: q.figure ? JSON.stringify(q.figure, null, 1) : "",
  }));
  const [figErr, setFigErr] = useState(false);
  const [open, setOpen] = useState(!q.validated);
  const save = useMutation({
    mutationFn: () => {
      let figure: unknown = null;
      try {
        figure = f.figure.trim() ? JSON.parse(f.figure) : null;
        setFigErr(false);
      } catch {
        setFigErr(true);
        throw new Error(t("exams.admin.figureInvalid"));
      }
      return api<QuestionStaff>(`/api/exams/papers/${paperId}/questions/${q.id}`, {
      method: "PATCH",
      body: JSON.stringify({
        statement: f.statement, points: f.points === "" ? null : Number(f.points.replace(",", ".")), answer_kind: f.answer_kind,
        expected: f.answer_kind === "open" ? null : f.expected, method: f.method, hints: lines(f.hints), solution: lines(f.solution),
        tips: lines(f.tips), criteria: lines(f.criteria),
        mistakes: lines(f.mistakes).map((l) => {
          const [answer, ...rest] = l.split("|");
          const old = q.mistakes.find((m) => m.answer === answer.trim());
          return { answer: answer.trim(), why: old?.why ?? "", feedback: rest.join("|").trim() };
        }),
        figure,
        validate: true,
      }),
    });
    },
    onSuccess: () => {
      setOpen(false);
      qc.invalidateQueries({ queryKey: ["exams", "paper", paperId] });
    },
  });
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const area = (k: keyof typeof f, label: string, rows = 3, hint?: string) => (
    <label className="block text-sm text-slate-700">{label}{hint && <span className="ms-1 text-xs text-slate-400">{hint}</span>}
      <textarea className={field} rows={rows} value={f[k]} onChange={set(k)} disabled={locked} />
    </label>
  );
  return (
    <Card>
      <div className="space-y-3">
        <button type="button" className="flex w-full flex-wrap items-baseline gap-2 text-start" onClick={() => setOpen(!open)}>
          <span className="rounded bg-brand-50 px-2 py-0.5 text-sm font-semibold text-brand-800">{q.number}</span>
          <span className="min-w-0 flex-1 text-slate-900">{q.statement}</span>
          <Pill cls={q.validated ? STATUS_CLS.published : STATUS_CLS.review}>{q.validated ? t("exams.admin.validated") : t("exams.admin.toReview")}</Pill>
        </button>
        {open && (
          <div className="space-y-3">
            {q.exercise && <p className="whitespace-pre-line rounded bg-slate-50 p-2 text-xs text-slate-600">{q.exercise}</p>}
            {area("statement", t("exams.admin.statement"), 2)}
            <div className="grid gap-3 sm:grid-cols-3">
              <label className="text-sm text-slate-700">{t("exams.admin.answerKind")}
                <select className={field} value={f.answer_kind} onChange={set("answer_kind")} disabled={locked}>
                  {(["value", "expression", "open"] as const).map((k) => <option key={k} value={k}>{t(`exams.kind.${k}`)}</option>)}
                </select>
              </label>
              <label className="text-sm text-slate-700">{t("exams.admin.expected")}
                <input className={field} value={f.expected} onChange={set("expected")} disabled={locked || f.answer_kind === "open"} />
              </label>
              <label className="text-sm text-slate-700">{t("exams.admin.points")}
                <input className={field} inputMode="decimal" value={f.points} onChange={set("points")} disabled={locked} />
              </label>
            </div>
            {area("method", t("exams.method"), 2)}
            {area("hints", t("exams.admin.hints"), 3, t("exams.admin.onePerLine"))}
            {area("solution", t("exams.correction"), 4, t("exams.admin.onePerLine"))}
            {area("mistakes", t("exams.admin.mistakes"), 3, t("exams.admin.mistakesHint"))}
            {area("criteria", t("exams.criteria"), 2, t("exams.admin.onePerLine"))}
            {area("tips", t("exams.admin.tips"), 2, t("exams.admin.onePerLine"))}
            {area("figure", t("exams.admin.figure"), 3, t("exams.admin.figureHint"))}
            {figErr && <p className="text-xs text-red-700">{t("exams.admin.figureInvalid")}</p>}
            {!locked && (
              <button type="button" className={btn} disabled={save.isPending} onClick={() => save.mutate()}>{t("exams.admin.saveValidate")}</button>
            )}
            {save.error && <ErrorBox error={save.error} />}
          </div>
        )}
      </div>
    </Card>
  );
}
