import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Card, ErrorBox, Loading } from "../components/ui";
import { api, type NextActivity, type StudentProgress } from "../lib/api";
import ChapterSummaryPage from "./ChapterSummaryPage";
import Exercise from "./Exercise";
import { ChapterCard } from "./MyProgress";

/* Tableau de bord unique (lot S2) : Classe → Matière → Chapitres. */

type Status = "draft" | "to_validate" | "published";
interface Chapter { code: string; title: string; status: Status; position: number; published_at: string | null }
interface CourseCard {
  code: string;
  label: string;
  subject: { code: string; label: string };
  group: { label: string; level: string | null } | null;
  students: number;
  chapters: Chapter[];
  teacher?: string | null;
  level: { code: string; label: string; order: number } | null;
  advice_open?: number;
}
interface HomeOut { role: string; classes?: CourseCard[]; subjects?: CourseCard[] }

const STATUS: Record<Status, { label: string; cls: string }> = {
  draft: { label: "Brouillon", cls: "bg-slate-100 text-slate-700 ring-slate-200" },
  to_validate: { label: "À valider", cls: "bg-amber-50 text-amber-800 ring-amber-200" },
  published: { label: "Publié", cls: "bg-emerald-50 text-emerald-800 ring-emerald-200" },
};
const pill = (s: Status) => <span className={`rounded-full px-2 py-0.5 text-xs ring-1 ${STATUS[s].cls}`}>{STATUS[s].label}</span>;
const useHome = () => useQuery({ queryKey: ["home"], queryFn: () => api<HomeOut>("/api/home") });

/* ------------------------------------------------------------------ enseignant */
export function MyClasses() {
  const q = useHome();
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const classes = q.data?.classes ?? [];
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">Mes classes</h1>
        <p className="text-sm text-slate-500">Vos niveaux, et dans chaque niveau le dossier de votre matière. Ouvrez une classe pour organiser ses chapitres.</p>
      </div>
      {classes.length === 0 && <p className="text-sm text-slate-500">Aucune classe ne vous est encore attribuée. Votre responsable d'établissement vous l'affecte dans « Mon établissement ».</p>}
      {levelsOf(classes).map(([lv, items]) => (
        <section key={lv.code} className="space-y-2">
          <h2 className="text-lg font-semibold text-slate-800">{lv.label}</h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {subjectsOf(items).map(([subject, cs]) => (
              <div key={subject} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <div className="flex items-center gap-2 text-base font-semibold text-slate-900"><span aria-hidden>📁</span>{subject}</div>
                <ul className="mt-2 space-y-1">
                  {cs.map((c) => {
                    const pub = c.chapters.filter((x) => x.status === "published").length;
                    return (
                      <li key={c.code}>
                        <Link to={`/mes-classes/${c.code}`} className="flex items-center justify-between rounded-md px-2 py-1.5 text-sm hover:bg-brand-50">
                          <span className="font-medium text-brand-800">{c.group?.label ?? c.label}</span>
                          <span className="text-xs text-slate-500">
                            {!!c.advice_open && <span className="mr-2 rounded-full bg-amber-100 px-2 py-0.5 text-amber-800" title="Conseils pour la classe">💡 {c.advice_open}</span>}
                            {c.students} élèves · {pub}/{c.chapters.length} publiés
                          </span>
                        </Link>
                      </li>
                    );
                  })}
                </ul>
              </div>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

const NO_LEVEL = { code: "", label: "Autres classes", order: 1e9 };
function levelsOf(cards: CourseCard[]): [NonNullable<CourseCard["level"]>, CourseCard[]][] {
  const by = new Map<string, [NonNullable<CourseCard["level"]>, CourseCard[]]>();
  for (const c of cards) {
    const lv = c.level ?? NO_LEVEL;
    if (!by.has(lv.code)) by.set(lv.code, [lv, []]);
    by.get(lv.code)![1].push(c);
  }
  return [...by.values()].sort((x, y) => x[0].order - y[0].order);
}
function subjectsOf(cards: CourseCard[]): [string, CourseCard[]][] {
  const by = new Map<string, CourseCard[]>();
  for (const c of cards) by.set(c.subject.label, [...(by.get(c.subject.label) ?? []), c]);
  return [...by.entries()];
}

interface ChaptersOut { course: CourseCard; chapters: Chapter[]; available: { code: string; title: string }[] }

export function CourseChapters() {
  const { courseCode } = useParams();
  const qc = useQueryClient();
  const key = ["chapters", courseCode];
  const q = useQuery({ queryKey: key, queryFn: () => api<ChaptersOut>(`/api/courses/${courseCode}/chapters`) });
  const [pick, setPick] = useState("");
  const done = () => { void qc.invalidateQueries({ queryKey: key }); void qc.invalidateQueries({ queryKey: ["home"] }); };
  const patch = useMutation({
    mutationFn: ({ code, body }: { code: string; body: { status?: Status; move?: number } }) =>
      api(`/api/courses/${courseCode}/chapters/${code}`, { method: "PATCH", body: JSON.stringify(body) }),
    onSuccess: done,
  });
  const add = useMutation({
    mutationFn: () => api(`/api/courses/${courseCode}/chapters`, { method: "POST", body: JSON.stringify({ pack: pick }) }),
    onSuccess: () => { setPick(""); done(); },
  });
  if (q.isLoading) return <Loading />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  const { course, chapters, available } = q.data;
  const next: Record<Status, { to: Status; label: string } | null> = {
    draft: { to: "to_validate", label: "Passer à valider" },
    to_validate: { to: "published", label: "Publier" },
    published: null,
  };
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Link to="/mes-classes" className="text-sm text-brand-700 hover:underline">← Mes classes</Link>
          <h1 className="text-2xl font-semibold text-slate-900">{course.subject.label} — {course.group?.label}</h1>
          <p className="text-sm text-slate-500">{course.students} élèves. Les élèves ne voient que les chapitres publiés.</p>
        </div>
        <div className="flex gap-2">
          <Link to={`/cours/${course.code}`} className="rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50">Suivre la classe</Link>
          <Link to={`/cours/${course.code}/ressources`} className="rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50">Déposer un document</Link>
        </div>
      </div>
      <AdviceBox courseCode={course.code} />
      <Card title="Chapitres, dans l'ordre de ma progression">
        {chapters.length === 0 && <p className="text-sm text-slate-500">Aucun chapitre pour l'instant.</p>}
        <ol className="divide-y divide-slate-100">
          {chapters.map((ch, i) => (
            <li key={ch.code} className="flex flex-wrap items-center gap-3 py-2">
              <span className="w-6 text-sm text-slate-400">{i + 1}.</span>
              <span className="flex-1 text-sm font-medium text-slate-800">{ch.title}</span>
              {pill(ch.status)}
              <div className="flex items-center gap-1">
                <button type="button" aria-label="Monter" disabled={i === 0 || patch.isPending} onClick={() => patch.mutate({ code: ch.code, body: { move: -1 } })} className="rounded px-1.5 text-slate-500 hover:bg-slate-100 disabled:opacity-30">↑</button>
                <button type="button" aria-label="Descendre" disabled={i === chapters.length - 1 || patch.isPending} onClick={() => patch.mutate({ code: ch.code, body: { move: 1 } })} className="rounded px-1.5 text-slate-500 hover:bg-slate-100 disabled:opacity-30">↓</button>
                {next[ch.status] && (
                  <button type="button" disabled={patch.isPending} onClick={() => patch.mutate({ code: ch.code, body: { status: next[ch.status]!.to } })} className="rounded-md bg-brand-600 px-3 py-1 text-xs font-medium text-white hover:bg-brand-700 disabled:opacity-50">
                    {next[ch.status]!.label}
                  </button>
                )}
                {ch.status !== "draft" && (
                  <button type="button" disabled={patch.isPending} onClick={() => patch.mutate({ code: ch.code, body: { status: "draft" } })} className="rounded-md border border-slate-300 px-3 py-1 text-xs hover:bg-slate-50">
                    {ch.status === "published" ? "Retirer" : "Brouillon"}
                  </button>
                )}
              </div>
            </li>
          ))}
        </ol>
        {patch.error && <ErrorBox error={patch.error} />}
        <div className="mt-4 border-t border-slate-100 pt-4">
          <p className="mb-2 text-sm font-medium text-slate-700">+ Ajouter un chapitre</p>
          {available.length > 0 ? (
            <div className="flex flex-wrap gap-2">
              <select value={pick} onChange={(e) => setPick(e.target.value)} className="rounded-md border border-slate-300 px-2 py-1.5 text-sm">
                <option value="">Chapitre de la bibliothèque…</option>
                {available.map((a) => <option key={a.code} value={a.code}>{a.title}</option>)}
              </select>
              <button type="button" disabled={!pick || add.isPending} onClick={() => add.mutate()} className="rounded-md bg-brand-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50">Ajouter en brouillon</button>
            </div>
          ) : (
            <p className="text-sm text-slate-500">Tous les chapitres disponibles dans cette matière sont déjà dans votre progression.</p>
          )}
          <p className="mt-2 text-xs text-slate-500">Pour un chapitre à partir de votre propre cours, déposez votre document : NEORYS en propose les compétences et les erreurs types, que vous validez.</p>
          {add.error && <ErrorBox error={add.error} />}
        </div>
      </Card>
    </div>
  );
}

/* ------------------------------------------------------------------ conseils pour la classe (S2 bis) */
interface Person { id: string; name: string }
interface Aid { id: string; label: string; content: string; activities?: { code: string; statement: string }[]; expected?: string | null }
interface Advice {
  id: string; kind: "misconception" | "activity"; target: string; status: string; share_at_open: number; students: number;
  title: string; detail: string; concerned: Person[]; others: Person[]; aids: Aid[]; capsule?: { id: string; title: string };
  aid: string | null; note: string | null; effect?: { before: number | null; now: number };
}
const pct = (x: number | null | undefined) => `${Math.round(100 * (x ?? 0))} %`;

function AdviceBox({ courseCode }: { courseCode: string }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["advice", courseCode], queryFn: () => api<{ open: Advice[]; followed: Advice[] }>(`/api/courses/${courseCode}/advice`) });
  const decide = useMutation({
    mutationFn: ({ id, decision, aid }: { id: string; decision: string; aid?: string }) =>
      api(`/api/courses/${courseCode}/advice/${id}/decision`, { method: "POST", body: JSON.stringify({ decision, aid }) }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["advice", courseCode] }); void qc.invalidateQueries({ queryKey: ["home"] }); },
  });
  const [open, setOpen] = useState<string | null>(null);
  if (q.isLoading || !q.data) return null;
  const { open: list, followed } = q.data;
  if (list.length === 0 && followed.length === 0) return null;
  return (
    <Card title="💡 Conseils pour la classe">
      {list.map((a) => (
        <div key={a.id} className="mb-4 rounded-lg border border-amber-200 bg-amber-50/50 p-3">
          <p className="text-sm font-semibold text-slate-900">
            {a.kind === "misconception" ? `${a.students} élèves sur ${Math.round(a.students / a.share_at_open)} (${pct(a.share_at_open)}) : ${a.title}` : a.title}
          </p>
          {a.detail && <p className="mt-1 text-xs text-slate-600">{a.detail}</p>}
          <p className="mt-1 text-xs text-slate-500">Élèves concernés : {a.concerned.map((p) => p.name).join(", ")}</p>
          <div className="mt-3 space-y-2">
            {a.aids.map((x) => (
              <div key={x.id} className="rounded-md border border-slate-200 bg-white p-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <button type="button" className="text-left text-sm font-medium text-brand-800 hover:underline" onClick={() => setOpen(open === a.id + x.id ? null : a.id + x.id)}>
                    {x.label}
                  </button>
                  <button type="button" disabled={decide.isPending} onClick={() => decide.mutate({ id: a.id, decision: "accept", aid: x.id })} className="rounded-md bg-brand-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-brand-700 disabled:opacity-50">
                    {x.id === "remediation" ? "Assigner aux élèves concernés" : "Je fais ça"}
                  </button>
                </div>
                {open === a.id + x.id && (
                  <div className="mt-2 text-sm text-slate-700">
                    <p>{x.content}</p>
                    {x.expected && <p className="mt-1 text-xs text-slate-500">Réponse attendue : {x.expected}</p>}
                    {x.activities && <ul className="mt-1 list-disc pl-5 text-xs">{x.activities.map((ac) => <li key={ac.code}>{ac.statement}</li>)}</ul>}
                  </div>
                )}
              </div>
            ))}
            {a.capsule && <Link to={`/cours/${courseCode}/capsules/${a.capsule.id}`} className="inline-block text-sm text-brand-700 hover:underline">Projeter la capsule « {a.capsule.title} » →</Link>}
          </div>
          <div className="mt-3 flex gap-2">
            <button type="button" onClick={() => decide.mutate({ id: a.id, decision: "postpone" })} className="rounded-md border border-slate-300 px-2.5 py-1 text-xs hover:bg-slate-50">Plus tard (7 jours)</button>
            <button type="button" onClick={() => decide.mutate({ id: a.id, decision: "dismiss" })} className="rounded-md border border-slate-300 px-2.5 py-1 text-xs hover:bg-slate-50">Écarter</button>
          </div>
        </div>
      ))}
      {decide.error && <ErrorBox error={decide.error} />}
      {followed.length > 0 && (
        <div>
          <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Aides lancées</p>
          <ul className="space-y-1 text-sm">
            {followed.map((a) => (
              <li key={a.id}>
                {a.title} — <span className="text-slate-500">{a.aids.find((x) => x.id === a.aid)?.label ?? a.aid}</span> :{" "}
                <span className={a.effect && a.effect.now < (a.effect.before ?? 0) ? "text-emerald-700" : "text-slate-600"}>
                  {pct(a.effect?.before)} des élèves concernés avant, {pct(a.effect?.now)} maintenant
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}

/* ------------------------------------------------------------------ élève */
export function StudentHome() {
  const q = useHome();
  const next = useQuery({ queryKey: ["next"], queryFn: () => api<NextActivity>("/api/students/me/next"), retry: false });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const subjects = q.data?.subjects ?? [];
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold text-slate-900">Ma classe</h1>
      {next.data && next.data.kind !== "done" && (
        <div className="rounded-xl border border-brand-200 bg-brand-50 p-4">
          <div className="text-xs font-semibold uppercase tracking-wide text-brand-700">Ta prochaine étape</div>
          <p className="mt-1 text-sm text-slate-800">{next.data.title ?? next.data.why}</p>
          {next.data.title && <p className="text-xs text-slate-600">{next.data.why}</p>}
          <Link to="/essai" className="mt-3 inline-block rounded-md bg-brand-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-700">Y aller</Link>
        </div>
      )}
      {subjects.length === 0 && <p className="text-sm text-slate-500">Tu n'es inscrit dans aucune classe pour l'instant.</p>}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
        {subjects.map((s) => (
          <Link key={s.code} to={`/moi/dossiers/${s.code}`} className="flex flex-col items-center rounded-xl border border-slate-200 bg-white p-4 text-center shadow-sm hover:border-brand-300 hover:shadow">
            <span className="text-4xl" aria-hidden>📁</span>
            <span className="mt-2 font-semibold text-slate-900">{s.subject.label}</span>
            <span className="text-xs text-slate-500">{s.chapters.length} chapitre{s.chapters.length > 1 ? "s" : ""}</span>
          </Link>
        ))}
      </div>
    </div>
  );
}

export function StudentFolder() {
  const { courseCode } = useParams();
  const q = useHome();
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const s = q.data?.subjects?.find((x) => x.code === courseCode);
  if (!s) return <p className="text-sm text-slate-500">Dossier introuvable.</p>;
  return (
    <div className="space-y-4">
      <Link to="/moi" className="text-sm text-brand-700 hover:underline">← Ma classe</Link>
      <h1 className="text-2xl font-semibold text-slate-900">📁 {s.subject.label}</h1>
      <p className="text-sm text-slate-500">{s.group?.label}{s.teacher ? ` · ${s.teacher}` : ""}</p>
      {s.chapters.length === 0 ? (
        <p className="text-sm text-slate-500">Ton professeur n'a pas encore publié de chapitre dans ce dossier.</p>
      ) : (
        <ol className="space-y-2">
          {s.chapters.map((ch, i) => (
            <li key={ch.code}>
              <Link to={`/moi/cours/${s.code}/chapitres/${ch.code}`} className="flex items-center gap-3 rounded-lg border border-slate-200 bg-white p-3 hover:border-brand-300">
                <span className="text-sm text-slate-400">{i + 1}.</span>
                <span className="font-medium text-brand-800">{ch.title}</span>
              </Link>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

const TABS = [
  { id: "cours", label: "Cours" },
  { id: "exercer", label: "M'exercer avec mon tuteur" },
  { id: "progression", label: "Ma progression" },
] as const;

export function StudentChapter() {
  const { courseCode, packCode } = useParams();
  const [tab, setTab] = useState<(typeof TABS)[number]["id"]>("cours");
  const prog = useQuery({ queryKey: ["progress", "me"], queryFn: () => api<StudentProgress>("/api/students/me/progress"), enabled: tab === "progression" });
  const ch = prog.data?.chapters.find((c) => c.chapter.code === packCode && c.course.code === courseCode);
  return (
    <div className="space-y-4">
      <Link to={`/moi/dossiers/${courseCode}`} className="text-sm text-brand-700 hover:underline print:hidden">← Le dossier</Link>
      <div role="tablist" className="flex flex-wrap gap-1 border-b border-slate-200 print:hidden">
        {TABS.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} type="button" onClick={() => setTab(t.id)}
            className={`-mb-px border-b-2 px-4 py-2 text-sm ${tab === t.id ? "border-brand-600 font-medium text-brand-700" : "border-transparent text-slate-600 hover:text-slate-900"}`}>
            {t.label}
          </button>
        ))}
      </div>
      {tab === "cours" && <ChapterSummaryPage />}
      {tab === "exercer" && <Exercise />}
      {tab === "progression" && (prog.isLoading ? <Loading /> : prog.error ? <ErrorBox error={prog.error} /> : ch ? <ChapterCard ch={ch} /> : <p className="text-sm text-slate-500">Pas encore de progression sur ce chapitre.</p>)}
    </div>
  );
}
