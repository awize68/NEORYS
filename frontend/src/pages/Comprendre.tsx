import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ErrorBox, Loading } from "../components/ui";
import { fmtNumber, t } from "../i18n";
import { api } from "../lib/api";
import { Consent, useSelectedChild } from "./Family";

/* « Comprendre » : l'IA explicative pour les parents. Questions toutes faites (réponses exactes construites à partir
 * des données de l'enfant) et question libre (IA, avec garde-fous ; question sensible → l'établissement). */

interface Menu { child: string; grades: { id: string; name: string; subject: string; score: number; below: boolean }[]; max: number }
interface Answer { answer: string; contact_teacher: boolean; source: "guide" | "ai" }
interface Turn { q: string; a?: Answer; error?: unknown }
type Ask = { topic: string; question?: string; grade_id?: string; label: string };

export function ComprendrePage() {
  const qc = useQueryClient();
  const child = useSelectedChild();
  const ok = !!child && child.consent && child.receives_grades;
  const menu = useQuery({ queryKey: ["explain", child?.id], queryFn: () => api<Menu>(`/api/parent/children/${child!.id}/explain`), enabled: ok });
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const [grade, setGrade] = useState("");
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    setTurns([]);
  }, [child?.id]);
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [turns]);

  const m = useMutation({
    mutationFn: (a: Ask) => api<Answer>(`/api/parent/children/${child!.id}/explain`, { method: "POST", body: JSON.stringify({ topic: a.topic, question: a.question, grade_id: a.grade_id }) }),
    onMutate: (a) => setTurns((x) => [...x, { q: a.label }]),
    onSuccess: (a) => setTurns((x) => x.map((tn, i) => (i === x.length - 1 ? { ...tn, a } : tn))),
    onError: (e) => setTurns((x) => x.map((tn, i) => (i === x.length - 1 ? { ...tn, error: e } : tn))),
  });

  if (!child) return <p className="text-sm text-slate-500">{t("family.noChild")}</p>;
  if (!child.consent) return <Consent child={child} onDone={() => qc.invalidateQueries({ queryKey: ["parent"] })} />;
  if (!child.receives_grades) return <p className="text-sm text-slate-500">{t("family.noGrades")}</p>;
  if (menu.isLoading) return <Loading />;
  if (menu.error) return <ErrorBox error={menu.error} />;
  const d = menu.data!;
  const name = d.child;
  const ready: Ask[] = [
    { topic: "overview", label: t("explain.q.overview", { name }) },
    { topic: "competencies", label: t("explain.q.competencies") },
    { topic: "tutor", label: t("explain.q.tutor") },
    { topic: "home", label: t("explain.q.home", { name }) },
  ];
  const send = (e: FormEvent) => {
    e.preventDefault();
    const q = text.trim();
    if (!q || m.isPending) return;
    m.mutate({ topic: "question", question: q, label: q });
    setText("");
  };
  const g = d.grades.find((x) => x.id === grade);

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">💬 {t("explain.title")}</h1>
        <p className="text-sm text-slate-600">{t("explain.intro", { name })}</p>
      </div>

      <div className="grid gap-2 sm:grid-cols-2">
        {ready.map((a) => (
          <button key={a.topic} type="button" disabled={m.isPending} onClick={() => m.mutate(a)}
            className="rounded-lg border border-violet-200 bg-violet-50 px-3 py-2 text-start text-sm font-medium text-violet-900 hover:bg-violet-100 disabled:opacity-50">
            {a.label}
          </button>
        ))}
      </div>

      {d.grades.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 bg-white p-3">
          <label className="text-sm text-slate-700" htmlFor="explain-grade">{t("explain.q.grade")}</label>
          <select id="explain-grade" value={grade} onChange={(e) => setGrade(e.target.value)} className="min-w-0 flex-1 rounded-md border border-slate-300 px-2 py-1.5 text-sm">
            <option value="">{t("explain.chooseGrade")}</option>
            {d.grades.map((x) => (
              <option key={x.id} value={x.id}>{`${x.subject} · ${x.name} · ${fmtNumber(x.score)}/${fmtNumber(d.max)}${x.below ? " ⚠" : ""}`}</option>
            ))}
          </select>
          <button type="button" disabled={!g || m.isPending}
            onClick={() => g && m.mutate({ topic: "grade", grade_id: g.id, label: t("explain.q.thisGrade", { name: g.name, score: `${fmtNumber(g.score)}/${fmtNumber(d.max)}` }) })}
            className="rounded-md bg-violet-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-violet-700 disabled:opacity-50">
            {t("explain.explain")}
          </button>
        </div>
      )}

      {turns.length > 0 && (
        <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4" aria-live="polite">
          {turns.map((tn, i) => (
            <div key={i} className="space-y-2">
              <div className="ms-auto w-fit max-w-[85%] rounded-2xl rounded-ee-sm bg-brand-600 px-3 py-2 text-sm text-white">{tn.q}</div>
              {tn.a ? (
                <div className="max-w-[92%] rounded-2xl rounded-es-sm bg-slate-100 px-3 py-2 text-sm text-slate-800">
                  <p className="whitespace-pre-line">{tn.a.answer}</p>
                  {tn.a.contact_teacher && <p className="mt-2 rounded-md bg-amber-50 px-2 py-1 text-xs text-amber-900 ring-1 ring-amber-200">{t("explain.contactSchool")}</p>}
                  <p className="mt-1 text-[11px] text-slate-400">{t(tn.a.source === "ai" ? "explain.byAi" : "explain.byGuide")}</p>
                </div>
              ) : tn.error ? (
                <ErrorBox error={tn.error} />
              ) : (
                <p className="text-sm text-slate-400">{t("explain.thinking")}</p>
              )}
            </div>
          ))}
          <div ref={end} />
        </div>
      )}

      <form onSubmit={send} className="flex gap-2">
        <input value={text} onChange={(e) => setText(e.target.value)} maxLength={500} placeholder={t("explain.placeholder")}
          className="min-w-0 flex-1 rounded-md border border-slate-300 px-3 py-2 text-sm" aria-label={t("explain.placeholder")} />
        <button type="submit" disabled={!text.trim() || m.isPending} className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50">{t("explain.send")}</button>
      </form>
      <p className="text-xs text-slate-500">{t("explain.disclaimer")}</p>
    </div>
  );
}
