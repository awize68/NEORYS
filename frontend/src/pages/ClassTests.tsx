import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Card, ErrorBox, Loading, Pill } from "../components/ui";
import { fmtDate, fmtPercent, t } from "../i18n";
import { api, tokenStore } from "../lib/api";

/** « Préparer un contrôle » (docs/29) : NEORYS propose les questions et dit pourquoi, le prof modifie puis valide ;
 * le contrôle validé s'importe dans Moodle (fichier Moodle XML), puis NEORYS lit les résultats question par
 * question et met à jour les compétences. Rien n'est installé dans Moodle. */

type Choice = { text: string; correct: boolean; misconception: string | null };
type Question = {
  id: string; activity: string; competency: string; points: number; relation: string; statement: string;
  answer: string; choices: Choice[]; reason: string; edited?: boolean;
};
type Test = {
  id: string; ref: string; title: string; status: "draft" | "validated"; competencies: string[];
  questions: Question[]; points: number; validated_at: string | null; moodle_quiz: string | null; last_read_at: string | null;
};
type CourseTests = {
  available: boolean; reason?: string; chapter?: string; students?: number;
  moodle?: { linked: boolean; name: string | null; course_url: string | null };
  competencies: { code: string; label: string; weak: number; questions: number }[];
  tests: Test[];
};
type Results = {
  students: number;
  competencies: { code: string; label: string; students: number; succeeded: number; struggling: string[] }[];
  misconceptions: { code: string; label: string; students: string[] }[];
  questions: { id: string; statement: string; competency: string; answered: number; success_rate: number | null; alert: boolean }[];
};

const btn = "rounded-md bg-brand-600 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50";
const btn2 = "rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-700 disabled:opacity-50";

export default function ClassTestsPage() {
  const { courseCode = "" } = useParams();
  const qc = useQueryClient();
  const key = ["class-tests", courseCode];
  const q = useQuery({ queryKey: key, queryFn: () => api<CourseTests>(`/api/class-tests/courses/${courseCode}`) });
  const [picked, setPicked] = useState<string[]>([]);
  const [title, setTitle] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const propose = useMutation({
    mutationFn: () => api<Test>(`/api/class-tests/courses/${courseCode}`, {
      method: "POST", body: JSON.stringify({ competencies: picked, title: title.trim() || null }),
    }),
    onSuccess: (tst) => { qc.invalidateQueries({ queryKey: key }); setOpen(tst.id); setPicked([]); setTitle(""); },
  });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const d = q.data!;
  if (!d.available) return <Card title={t("ctests.title")}><p className="text-slate-600">{d.reason}</p></Card>;
  const label = (c: string) => d.competencies.find((x) => x.code === c)?.label ?? c;

  return (
    <div className="space-y-6">
      <div>
        <Link to={`/cours/${courseCode}`} className="text-sm text-brand-700 hover:underline">← {t("ctests.back")}</Link>
        <h1 className="mt-1 text-xl font-semibold text-slate-900">{t("ctests.title")}</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-600">{t("ctests.intro")}</p>
      </div>

      <Card title={t("ctests.new")}>
        <p className="mb-3 text-sm text-slate-600">{t("ctests.pick", { chapter: d.chapter ?? "" })}</p>
        <ul className="grid gap-2 sm:grid-cols-2">
          {d.competencies.map((c) => (
            <li key={c.code}>
              <label className={`flex items-start gap-2 rounded-md border p-2 text-sm ${c.questions ? "border-slate-200" : "border-slate-100 opacity-50"}`}>
                <input type="checkbox" className="mt-1" disabled={!c.questions} checked={picked.includes(c.code)}
                  onChange={(e) => setPicked(e.target.checked ? [...picked, c.code].slice(0, 4) : picked.filter((x) => x !== c.code))} />
                <span>
                  <span className="font-medium">{c.code}</span> · {c.label}
                  <span className="block text-xs text-slate-500">
                    {c.questions ? t("ctests.weak", { n: c.weak, total: d.students ?? 0 }) : t("ctests.noQuestion")}
                  </span>
                </span>
              </label>
            </li>
          ))}
        </ul>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder={t("ctests.titlePlaceholder")}
            className="min-w-64 flex-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm" />
          <button type="button" className={btn} disabled={!picked.length || propose.isPending} onClick={() => propose.mutate()}>
            {propose.isPending ? t("common.loading") : t("ctests.propose")}
          </button>
        </div>
        {propose.error && <p className="mt-2 text-sm text-rose-700">{(propose.error as Error).message}</p>}
      </Card>

      {d.tests.length === 0 && <p className="text-sm text-slate-500">{t("ctests.none")}</p>}
      {d.tests.map((tst) => (
        <Card key={tst.id} title={tst.title} actions={
          <button type="button" className="text-sm text-brand-700 hover:underline" onClick={() => setOpen(open === tst.id ? null : tst.id)}>
            {open === tst.id ? t("ctests.close") : t("ctests.open")}
          </button>}>
          <div className="flex flex-wrap items-center gap-2 text-sm text-slate-600">
            <Pill cls={tst.status === "validated" ? "bg-emerald-50 text-emerald-800 ring-emerald-200" : "bg-amber-50 text-amber-800 ring-amber-200"}>
              {tst.status === "validated" ? t("ctests.validated") : t("ctests.draft")}
            </Pill>
            <span>{t("ctests.summary", { n: tst.questions.length, points: tst.points, ref: tst.ref })}</span>
            {tst.competencies.map((c) => <Pill key={c}>{c}</Pill>)}
            {tst.moodle_quiz && <span className="text-xs text-slate-500">{t("ctests.readFrom", { quiz: tst.moodle_quiz })}</span>}
          </div>
          {open === tst.id && (tst.status === "draft"
            ? <Editor test={tst} courseCode={courseCode} label={label} />
            : <Validated test={tst} moodle={d.moodle} courseCode={courseCode} />)}
        </Card>
      ))}
    </div>
  );
}

function Editor({ test, courseCode, label }: { test: Test; courseCode: string; label: (c: string) => string }) {
  const qc = useQueryClient();
  const [qs, setQs] = useState<Question[]>(test.questions);
  const [title, setTitle] = useState(test.title);
  const [alts, setAlts] = useState<{ at: number; list: Question[] } | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["class-tests", courseCode] });
  const body = () => JSON.stringify({
    title, questions: qs.map((q) => ({ activity: q.activity, competency: q.competency, points: q.points, relation: q.relation, reason: q.reason })),
  });
  const save = useMutation({
    mutationFn: () => api<Test>(`/api/class-tests/${test.id}`, { method: "PUT", body: body() }),
    onSuccess: (tst) => { setQs(tst.questions); refresh(); },
  });
  const validate = useMutation({
    mutationFn: async () => {
      await api<Test>(`/api/class-tests/${test.id}`, { method: "PUT", body: body() });
      return api<Test>(`/api/class-tests/${test.id}/validate`, { method: "POST" });
    },
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: () => api(`/api/class-tests/${test.id}`, { method: "DELETE" }).catch(() => null),
    onSuccess: refresh,
  });
  const findAlts = useMutation({
    mutationFn: (i: number) => api<Question[]>(`/api/class-tests/${test.id}/alternatives?competency=${qs[i].competency}`).then((list) => ({ at: i, list })),
    onSuccess: setAlts,
  });
  const set = (i: number, patch: Partial<Question>) => setQs(qs.map((q, k) => (k === i ? { ...q, ...patch } : q)));
  const move = (i: number, by: number) => {
    const j = i + by;
    if (j < 0 || j >= qs.length) return;
    const next = [...qs];
    [next[i], next[j]] = [next[j], next[i]];
    setQs(next);
  };
  const dirty = JSON.stringify(qs.map((q) => [q.activity, q.points, q.relation])) !== JSON.stringify(test.questions.map((q) => [q.activity, q.points, q.relation])) || title !== test.title;
  const err = save.error ?? validate.error ?? findAlts.error;

  return (
    <div className="mt-4 space-y-3">
      <p className="text-sm text-slate-600">{t("ctests.editIntro")}</p>
      <input value={title} onChange={(e) => setTitle(e.target.value)} className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm" />
      <ol className="space-y-3">
        {qs.map((q, i) => (
          <li key={`${q.activity}-${i}`} className="rounded-lg border border-slate-200 p-3">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <span className="font-medium text-slate-900">{i + 1}. {q.statement}</span>
              <span className="text-xs text-slate-500">{q.competency} · {label(q.competency)}</span>
            </div>
            <p className="mt-1 text-sm text-slate-600"><span className="font-medium">{t("ctests.why")}</span> {q.reason}</p>
            <ul className="mt-2 flex flex-wrap gap-1.5 text-sm">
              {q.choices.map((c) => (
                <li key={c.text} className={`rounded-md px-2 py-0.5 ring-1 ${c.correct ? "bg-emerald-50 ring-emerald-200" : "bg-slate-50 ring-slate-200"}`}
                  title={c.misconception ? t("ctests.choiceError", { code: c.misconception }) : undefined}>
                  {c.text}{c.correct ? " ✓" : c.misconception ? ` · ${c.misconception}` : ""}
                </li>
              ))}
            </ul>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
              <label className="flex items-center gap-1">{t("ctests.equation")}
                <input value={q.relation} onChange={(e) => set(i, { relation: e.target.value })} className="w-44 rounded-md border border-slate-300 px-2 py-1" />
              </label>
              <label className="flex items-center gap-1">{t("ctests.points")}
                <input type="number" min={0.5} max={20} step={0.5} value={q.points} onChange={(e) => set(i, { points: Number(e.target.value) })}
                  className="w-20 rounded-md border border-slate-300 px-2 py-1" />
              </label>
              <button type="button" className="text-slate-600 hover:underline" onClick={() => move(i, -1)} disabled={i === 0}>↑</button>
              <button type="button" className="text-slate-600 hover:underline" onClick={() => move(i, 1)} disabled={i === qs.length - 1}>↓</button>
              <button type="button" className="text-brand-700 hover:underline" onClick={() => findAlts.mutate(i)}>{t("ctests.replace")}</button>
              <button type="button" className="text-rose-700 hover:underline" disabled={qs.length === 1} onClick={() => setQs(qs.filter((_, k) => k !== i))}>{t("ctests.remove")}</button>
            </div>
            {alts?.at === i && (
              <div className="mt-2 rounded-md bg-slate-50 p-2 text-sm">
                {alts.list.length === 0 && <p className="text-slate-500">{t("ctests.noAlternative")}</p>}
                {alts.list.slice(0, 5).map((a) => (
                  <button key={a.activity} type="button" className="block w-full rounded px-2 py-1 text-start hover:bg-white"
                    onClick={() => { set(i, { ...a, competency: q.competency, points: q.points }); setAlts(null); }}>
                    {a.statement} <span className="text-xs text-slate-500">· {a.reason}</span>
                  </button>
                ))}
              </div>
            )}
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap gap-2">
        <button type="button" className={btn2} disabled={!dirty || save.isPending} onClick={() => save.mutate()}>{t("common.save")}</button>
        <button type="button" className={btn} disabled={validate.isPending} onClick={() => validate.mutate()}>{t("ctests.validate")}</button>
        <button type="button" className="px-2 text-sm text-slate-500 hover:underline" onClick={() => remove.mutate()}>{t("ctests.delete")}</button>
      </div>
      <p className="text-xs text-slate-500">{t("ctests.validateNote")}</p>
      {err && <p className="text-sm text-rose-700">{(err as Error).message}</p>}
    </div>
  );
}

function Validated({ test, moodle, courseCode }: { test: Test; moodle?: CourseTests["moodle"]; courseCode: string }) {
  const qc = useQueryClient();
  const key = ["class-tests", "results", test.id];
  const r = useQuery({ queryKey: key, queryFn: () => api<Results>(`/api/class-tests/${test.id}/results`) });
  const read = useMutation({
    mutationFn: () => api<Results>(`/api/class-tests/${test.id}/read`, { method: "POST" }),
    onSuccess: (d) => { qc.setQueryData(key, d); qc.invalidateQueries({ queryKey: ["class-tests", courseCode] }); },
  });
  const download = async () => {
    const res = await fetch(`/api/class-tests/${test.id}/moodle.xml`, { headers: { Authorization: `Bearer ${tokenStore.get() ?? ""}` } });
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = `neorys-${test.ref}.xml`;
    a.click();
    URL.revokeObjectURL(url);
  };
  const res = r.data;
  return (
    <div className="mt-4 space-y-4">
      <div className="rounded-lg bg-slate-50 p-3 text-sm">
        <p className="font-medium text-slate-900">{t("ctests.install")}</p>
        <ol className="mt-2 list-decimal space-y-1 ps-5 text-slate-700">
          <li><button type="button" className="text-brand-700 hover:underline" onClick={download}>{t("ctests.step1", { ref: test.ref })}</button></li>
          <li>
            {t("ctests.step2")}{" "}
            {moodle?.course_url && <a className="text-brand-700 hover:underline" href={moodle.course_url} target="_blank" rel="noreferrer">{t("ctests.openMoodle")}</a>}
          </li>
          <li>{t("ctests.step3")}</li>
        </ol>
        {!moodle?.linked && <p className="mt-2 text-amber-700">{t("ctests.notLinked")}</p>}
      </div>

      <div className="flex flex-wrap items-center gap-2 text-sm text-slate-600">
        <span>{test.last_read_at ? t("ctests.lastRead", { at: fmtDate(test.last_read_at) }) : t("ctests.autoRead")}</span>
        <button type="button" className={btn2} disabled={!moodle?.linked || read.isPending} onClick={() => read.mutate()}>{t("ctests.readNow")}</button>
      </div>
      {read.error && <p className="text-sm text-rose-700">{(read.error as Error).message}</p>}

      {res && res.students === 0 && <p className="text-sm text-slate-500">{t("ctests.noResult")}</p>}
      {res && res.students > 0 && (
        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <p className="mb-2 text-sm font-medium text-slate-900">{t("ctests.byCompetency", { n: res.students })}</p>
            <ul className="space-y-2 text-sm">
              {res.competencies.map((c) => (
                <li key={c.code} className="rounded-md border border-slate-200 p-2">
                  <span className="font-medium">{c.code}</span> · {c.label}
                  <span className="block text-slate-700">{t("ctests.succeeded", { ok: c.succeeded, n: c.students })}</span>
                  {c.struggling.length > 0 && <span className="block text-xs text-slate-500">{t("ctests.struggling", { names: c.struggling.join(", ") })}</span>}
                </li>
              ))}
            </ul>
          </div>
          <div className="space-y-3">
            <div>
              <p className="mb-2 text-sm font-medium text-slate-900">{t("ctests.errors")}</p>
              {res.misconceptions.length === 0 && <p className="text-sm text-slate-500">{t("ctests.noError")}</p>}
              <ul className="space-y-1 text-sm">
                {res.misconceptions.map((e) => (
                  <li key={e.code}><span className="font-medium">{e.label}</span> <span className="text-slate-500">· {e.students.join(", ")}</span></li>
                ))}
              </ul>
            </div>
            <div>
              <p className="mb-2 text-sm font-medium text-slate-900">{t("ctests.questions")}</p>
              <ul className="space-y-1 text-sm">
                {res.questions.map((q) => (
                  <li key={q.id} className={q.alert ? "text-rose-700" : "text-slate-700"}>
                    {q.id} · {q.statement} — {q.success_rate === null ? "—" : fmtPercent(q.success_rate)}
                    {q.alert && <span className="block text-xs">{t("ctests.alert")}</span>}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}
      <p className="text-xs text-slate-500">{t("ctests.howCounted")}</p>
    </div>
  );
}

/** Lien depuis le tableau de bord du cours. */
export function ClassTestsLink({ courseCode }: { courseCode: string }) {
  return (
    <Card title={t("ctests.title")}>
      <p className="text-sm text-slate-600">{t("ctests.teaser")}</p>
      <Link to={`/cours/${courseCode}/controles`} className="mt-2 inline-block text-sm font-medium text-brand-700 hover:underline">
        {t("ctests.go")}
      </Link>
    </Card>
  );
}
