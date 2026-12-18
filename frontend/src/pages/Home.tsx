import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MyGradesCard } from "./Grades";
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Card, ErrorBox, Loading } from "../components/ui";
import { api, type NextActivity, type StudentProgress } from "../lib/api";
import { fmtPercent, t } from "../i18n";
import ChapterSummaryPage from "./ChapterSummaryPage";
import Exercise from "./Exercise";
import { ChapterCard } from "./MyProgress";

/* Tableau de bord unique (lot S2) : Classe → Matière → Chapitres. */

type Status = "draft" | "to_validate" | "published";
interface Chapter { code: string; title: string; status: Status; position: number; published_at: string | null; section: string | null; classes?: Record<string, { status: Status }> }
interface Section { id: string; title: string }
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
  sections?: Section[];
  plan?: { id: string; owner: string | null };
}
interface HomeOut { role: string; classes?: CourseCard[]; subjects?: CourseCard[] }

const STATUS: Record<Status, string> = {
  draft: "bg-slate-100 text-slate-700 ring-slate-200",
  to_validate: "bg-amber-50 text-amber-800 ring-amber-200",
  published: "bg-emerald-50 text-emerald-800 ring-emerald-200",
};
const pill = (s: Status) => <span className={`rounded-full px-2 py-0.5 text-xs ring-1 ${STATUS[s]}`}>{t(`chapter.${s}`)}</span>;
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
        <h1 className="text-2xl font-semibold text-slate-900">{t("nav.myClasses")}</h1>
        <p className="text-sm text-slate-500">{t("home.myClassesIntro")}</p>
      </div>
      {classes.length === 0 && <p className="text-sm text-slate-500">{t("home.noClass")}</p>}
      {levelsOf(classes).map(([lv, items]) => (
        <section key={lv.code} className="space-y-2">
          <h2 className="text-lg font-semibold text-slate-800">{lv.label}</h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {subjectsOf(items).map(([plan, cs]) => (
              <div key={plan} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <Link to={`/mes-classes/${cs[0].code}`} className="flex items-center gap-2 text-base font-semibold text-slate-900 hover:text-brand-800">
                  <span aria-hidden>📁</span>{cs[0].subject.label}
                  {cs[0].plan?.owner && <span className="text-xs font-normal text-slate-500">· {cs[0].plan.owner}</span>}
                </Link>
                <ul className="mt-2 space-y-1">
                  {cs.map((c) => {
                    const pub = c.chapters.filter((x) => x.status === "published").length;
                    return (
                      <li key={c.code}>
                        <Link to={`/mes-classes/${c.code}`} className="flex items-center justify-between rounded-md px-2 py-1.5 text-sm hover:bg-brand-50">
                          <span className="font-medium text-brand-800">{c.group?.label ?? c.label}</span>
                          <span className="text-xs text-slate-500">
                            {!!c.advice_open && <span className="me-2 rounded-full bg-amber-100 px-2 py-0.5 text-amber-800" title={t("home.adviceTitle")}>💡 {c.advice_open}</span>}
                            {t("home.classStats", { students: c.students, published: pub, total: c.chapters.length })}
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

const NO_LEVEL = { code: "", get label() { return t("home.otherClasses"); }, order: 1e9 };
function levelsOf(cards: CourseCard[]): [NonNullable<CourseCard["level"]>, CourseCard[]][] {
  const by = new Map<string, [NonNullable<CourseCard["level"]>, CourseCard[]]>();
  for (const c of cards) {
    const lv = c.level ?? NO_LEVEL;
    if (!by.has(lv.code)) by.set(lv.code, [lv, []]);
    by.get(lv.code)![1].push(c);
  }
  return [...by.values()].sort((x, y) => x[0].order - y[0].order);
}
/** Une carte par progression (niveau × matière de l'enseignant), avec ses classes. */
function subjectsOf(cards: CourseCard[]): [string, CourseCard[]][] {
  const by = new Map<string, CourseCard[]>();
  for (const c of cards) {
    const k = c.plan?.id ?? c.code;
    by.set(k, [...(by.get(k) ?? []), c]);
  }
  return [...by.entries()];
}

interface ChaptersOut {
  course: CourseCard; plan: { id: string; level: string | null }; classes: { code: string; label: string; students: number }[];
  chapters: Chapter[]; sections: Section[]; available: { code: string; title: string }[];
}

/** Chapitres rangés : d'abord ceux de la racine du dossier, puis chaque sous-dossier dans l'ordre. */
function tree(chapters: Chapter[], sections: Section[]): { section: Section | null; chapters: Chapter[] }[] {
  return [null, ...sections].map((sec) => ({ section: sec, chapters: chapters.filter((c) => c.section === (sec?.id ?? null)) }));
}

export function CourseChapters() {
  const { courseCode } = useParams();
  const qc = useQueryClient();
  const key = ["chapters", courseCode];
  const q = useQuery({ queryKey: key, queryFn: () => api<ChaptersOut>(`/api/courses/${courseCode}/chapters`) });
  const [pick, setPick] = useState("");
  const done = () => { void qc.invalidateQueries({ queryKey: key }); void qc.invalidateQueries({ queryKey: ["home"] }); };
  const patch = useMutation({
    mutationFn: ({ code, body }: { code: string; body: { status?: Status; move?: number; section?: string | null; classes?: string[] } }) =>
      api(`/api/courses/${courseCode}/chapters/${code}`, { method: "PATCH", body: JSON.stringify(body) }),
    onSuccess: done,
  });
  const add = useMutation({
    mutationFn: () => api(`/api/courses/${courseCode}/chapters`, { method: "POST", body: JSON.stringify({ pack: pick }) }),
    onSuccess: () => { setPick(""); done(); },
  });
  const [newSection, setNewSection] = useState("");
  const [choosing, setChoosing] = useState<{ chapter: string; to: Status; off: string[] } | null>(null);
  const sectionCall = useMutation({
    mutationFn: ({ id, method, body }: { id?: string; method: string; body?: unknown }) =>
      api(`/api/courses/${courseCode}/sections${id ? `/${id}` : ""}`, { method, body: body ? JSON.stringify(body) : undefined }),
    onSuccess: () => { setNewSection(""); done(); },
  });
  if (q.isLoading) return <Loading />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  const { course, chapters, sections, available, classes } = q.data;
  const many = classes.length > 1;
  const busy = patch.isPending || sectionCall.isPending;
  const next: Record<Status, { to: Status; label: string } | null> = {
    draft: { to: "to_validate", label: t("home.toValidateAction") },
    to_validate: { to: "published", label: t("home.publish") },
    published: null,
  };
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Link to="/mes-classes" className="text-sm text-brand-700 hover:underline">{t("common.backTo", { label: t("nav.myClasses") })}</Link>
          <h1 className="text-2xl font-semibold text-slate-900">{course.subject.label}{course.level ? ` — ${course.level.label}` : ""}</h1>
          <p className="text-sm text-slate-500">
            {classes.length > 1
              ? t("plan.sharedBy", { classes: classes.map((c) => c.label).join(", ") })
              : t("home.studentsOnlyPublished", { students: course.students })}
          </p>
        </div>
        <div className="flex gap-2">
          <Link to={`/cours/${course.code}`} className="rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50">{t("nav.followClass")}</Link>
          <Link to={`/cours/${course.code}/ressources`} className="rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50">{t("home.uploadDocument")}</Link>
        </div>
      </div>
      {classes.map((c) => <AdviceBox key={c.code} courseCode={c.code} classLabel={many ? c.label : undefined} />)}
      <Card title={t("home.chaptersInOrder")}>
        {chapters.length === 0 && <p className="text-sm text-slate-500">{t("home.noChapter")}</p>}
        {tree(chapters, sections).map((group, gi) => (
          <div key={group.section?.id ?? "racine"} className={group.section ? "mt-4" : ""}>
            {group.section && (
              <SectionHeader section={group.section} first={gi === 1} last={gi === sections.length} empty={group.chapters.length === 0} busy={busy}
                onRename={(title) => sectionCall.mutate({ id: group.section!.id, method: "PATCH", body: { title } })}
                onMove={(move) => sectionCall.mutate({ id: group.section!.id, method: "PATCH", body: { move } })}
                onDelete={() => sectionCall.mutate({ id: group.section!.id, method: "DELETE" })} />
            )}
            {group.section && group.chapters.length === 0 && <p className="ps-6 text-xs text-slate-400">{t("folders.empty")}</p>}
            <ol className={`divide-y divide-slate-100 ${group.section ? "ms-3 border-s border-slate-100 ps-3" : ""}`}>
          {group.chapters.map((ch, i) => (
            <li key={ch.code} className="flex flex-wrap items-center gap-3 py-2">
              <span className="w-6 text-sm text-slate-400">{i + 1}.</span>
              <span className="flex-1 text-sm font-medium text-slate-800">
                {ch.title}
                {many && (
                  <span className="mt-1 flex flex-wrap gap-1">
                    {classes.map((c) => {
                      const st = ch.classes?.[c.code]?.status ?? "draft";
                      return (
                        <button key={c.code} type="button" disabled={busy} title={t("plan.toggle", { label: c.label })}
                          onClick={() => patch.mutate({ code: ch.code, body: { status: st === "published" ? "draft" : "published", classes: [c.code] } })}
                          className={`rounded-full px-2 py-0.5 text-xs font-normal ring-1 ${STATUS[st]}`}>
                          {c.label} · {t(`chapter.${st}`)}
                        </button>
                      );
                    })}
                  </span>
                )}
              </span>
              {!many && pill(ch.status)}
              <div className="flex items-center gap-1">
                {sections.length > 0 && (
                  <select aria-label={t("folders.moveTo")} value={ch.section ?? ""} disabled={busy} onChange={(e) => patch.mutate({ code: ch.code, body: { section: e.target.value || null } })} className="max-w-40 rounded-md border border-slate-300 px-1.5 py-0.5 text-xs">
                    <option value="">{t("folders.root")}</option>
                    {sections.map((x) => <option key={x.id} value={x.id}>📂 {x.title}</option>)}
                  </select>
                )}
                <button type="button" aria-label={t("home.moveUp")} disabled={i === 0 || busy} onClick={() => patch.mutate({ code: ch.code, body: { move: -1 } })} className="rounded px-1.5 text-slate-500 hover:bg-slate-100 disabled:opacity-30">↑</button>
                <button type="button" aria-label={t("home.moveDown")} disabled={i === group.chapters.length - 1 || busy} onClick={() => patch.mutate({ code: ch.code, body: { move: 1 } })} className="rounded px-1.5 text-slate-500 hover:bg-slate-100 disabled:opacity-30">↓</button>
                {next[ch.status] && (
                  <button type="button" disabled={patch.isPending}
                    onClick={() => (many ? setChoosing({ chapter: ch.code, to: next[ch.status]!.to, off: [] }) : patch.mutate({ code: ch.code, body: { status: next[ch.status]!.to } }))}
                    className="rounded-md bg-brand-600 px-3 py-1 text-xs font-medium text-white hover:bg-brand-700 disabled:opacity-50">
                    {many ? `${next[ch.status]!.label}…` : next[ch.status]!.label}
                  </button>
                )}
                {ch.status !== "draft" && (
                  <button type="button" disabled={patch.isPending} onClick={() => patch.mutate({ code: ch.code, body: { status: "draft" } })} className="rounded-md border border-slate-300 px-3 py-1 text-xs hover:bg-slate-50">
                    {(() => { const l = ch.status === "published" ? t("home.unpublish") : t("home.backToDraft"); return many ? t("plan.forAll", { action: l }) : l; })()}
                  </button>
                )}
              </div>
              {choosing?.chapter === ch.code && (
                <div className="flex w-full flex-wrap items-center gap-3 rounded-md bg-slate-50 px-3 py-2 text-sm">
                  <span className="text-slate-600">{t("share.forWhich")}</span>
                  {classes.map((c) => (
                    <label key={c.code} className="inline-flex items-center gap-1">
                      <input type="checkbox" checked={!choosing.off.includes(c.code)}
                        onChange={(e) => setChoosing({ ...choosing, off: e.target.checked ? choosing.off.filter((x) => x !== c.code) : [...choosing.off, c.code] })} />
                      {c.label}
                    </label>
                  ))}
                  <button type="button" disabled={busy || choosing.off.length === classes.length}
                    onClick={() => { patch.mutate({ code: ch.code, body: { status: choosing.to, classes: classes.map((c) => c.code).filter((x) => !choosing.off.includes(x)) } }); setChoosing(null); }}
                    className="rounded-md bg-brand-600 px-3 py-1 text-xs font-medium text-white hover:bg-brand-700 disabled:opacity-50">{t("share.confirm")}</button>
                  <button type="button" onClick={() => setChoosing(null)} className="text-xs text-slate-500 hover:underline">{t("common.cancel")}</button>
                </div>
              )}
            </li>
          ))}
            </ol>
          </div>
        ))}
        {sectionCall.error && <ErrorBox error={sectionCall.error} />}
        <form className="mt-4 flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); if (newSection.trim()) sectionCall.mutate({ method: "POST", body: { title: newSection } }); }}>
          <input value={newSection} onChange={(e) => setNewSection(e.target.value)} placeholder={t("folders.newPlaceholder")} className="w-72 rounded-md border border-slate-300 px-2 py-1.5 text-sm" />
          <button disabled={!newSection.trim() || busy} className="rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50 disabled:opacity-50">{t("folders.create")}</button>
          <span className="self-center text-xs text-slate-500">{t(many ? "folders.hintShared" : "folders.hint")}</span>
        </form>
        {patch.error && <ErrorBox error={patch.error} />}
        <div className="mt-4 border-t border-slate-100 pt-4">
          <p className="mb-2 text-sm font-medium text-slate-700">{t("home.addChapter")}</p>
          {available.length > 0 ? (
            <div className="flex flex-wrap gap-2">
              <select value={pick} onChange={(e) => setPick(e.target.value)} className="rounded-md border border-slate-300 px-2 py-1.5 text-sm">
                <option value="">{t("home.libraryChapter")}</option>
                {available.map((a) => <option key={a.code} value={a.code}>{a.title}</option>)}
              </select>
              <button type="button" disabled={!pick || add.isPending} onClick={() => add.mutate()} className="rounded-md bg-brand-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50">{t("home.addAsDraft")}</button>
            </div>
          ) : (
            <p className="text-sm text-slate-500">{t("home.allChaptersUsed")}</p>
          )}
          <p className="mt-2 text-xs text-slate-500">{t("home.ownCourseHint")}</p>
          {add.error && <ErrorBox error={add.error} />}
        </div>
      </Card>
    </div>
  );
}

function SectionHeader({ section, first, last, empty, busy, onRename, onMove, onDelete }: {
  section: Section; first: boolean; last: boolean; empty: boolean; busy: boolean;
  onRename: (title: string) => void; onMove: (move: number) => void; onDelete: () => void;
}) {
  const [edit, setEdit] = useState<string | null>(null);
  const btn = "rounded px-1.5 text-xs text-slate-500 hover:bg-slate-100 disabled:opacity-30";
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 pb-1">
      {edit === null ? (
        <span className="text-sm font-semibold text-slate-800">📂 {section.title}</span>
      ) : (
        <form className="flex gap-1" onSubmit={(e) => { e.preventDefault(); if (edit.trim()) onRename(edit); setEdit(null); }}>
          <input autoFocus value={edit} onChange={(e) => setEdit(e.target.value)} aria-label={t("folders.rename")} className="rounded border border-slate-300 px-2 py-0.5 text-sm" />
          <button className="rounded bg-brand-600 px-2 text-xs text-white">{t("common.save")}</button>
        </form>
      )}
      <div className="ms-auto flex items-center gap-1">
        <button type="button" className={btn} disabled={busy} onClick={() => setEdit(section.title)}>{t("folders.rename")}</button>
        <button type="button" className={btn} aria-label={t("home.moveUp")} disabled={first || busy} onClick={() => onMove(-1)}>↑</button>
        <button type="button" className={btn} aria-label={t("home.moveDown")} disabled={last || busy} onClick={() => onMove(1)}>↓</button>
        <button type="button" className={btn} disabled={!empty || busy} title={empty ? undefined : t("folders.notEmpty")} onClick={onDelete}>{t("common.delete")}</button>
      </div>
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
const pct = (x: number | null | undefined) => fmtPercent(x ?? 0);

function AdviceBox({ courseCode, classLabel }: { courseCode: string; classLabel?: string }) {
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
    <Card title={`💡 ${t("home.adviceTitle")}${classLabel ? ` · ${classLabel}` : ""}`}>
      {list.map((a) => (
        <div key={a.id} className="mb-4 rounded-lg border border-amber-200 bg-amber-50/50 p-3">
          <p className="text-sm font-semibold text-slate-900">
            {a.kind === "misconception" ? t("advice.studentsShare", { students: a.students, total: Math.round(a.students / a.share_at_open), share: pct(a.share_at_open), title: a.title }) : a.title}
          </p>
          {a.detail && <p className="mt-1 text-xs text-slate-600">{a.detail}</p>}
          <p className="mt-1 text-xs text-slate-500">{t("advice.concerned", { names: a.concerned.map((p) => p.name).join(", ") })}</p>
          <div className="mt-3 space-y-2">
            {a.aids.map((x) => (
              <div key={x.id} className="rounded-md border border-slate-200 bg-white p-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <button type="button" className="text-start text-sm font-medium text-brand-800 hover:underline" onClick={() => setOpen(open === a.id + x.id ? null : a.id + x.id)}>
                    {x.label}
                  </button>
                  <button type="button" disabled={decide.isPending} onClick={() => decide.mutate({ id: a.id, decision: "accept", aid: x.id })} className="rounded-md bg-brand-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-brand-700 disabled:opacity-50">
                    {x.id === "remediation" ? t("advice.assign") : t("advice.doIt")}
                  </button>
                </div>
                {open === a.id + x.id && (
                  <div className="mt-2 text-sm text-slate-700">
                    <p>{x.content}</p>
                    {x.expected && <p className="mt-1 text-xs text-slate-500">{t("advice.expected", { answer: x.expected })}</p>}
                    {x.activities && <ul className="mt-1 list-disc ps-5 text-xs">{x.activities.map((ac) => <li key={ac.code}>{ac.statement}</li>)}</ul>}
                  </div>
                )}
              </div>
            ))}
            {a.capsule && <Link to={`/cours/${courseCode}/capsules/${a.capsule.id}`} className="inline-block text-sm text-brand-700 hover:underline">{t("advice.projectCapsule", { title: a.capsule.title })}</Link>}
          </div>
          <div className="mt-3 flex gap-2">
            <button type="button" onClick={() => decide.mutate({ id: a.id, decision: "postpone" })} className="rounded-md border border-slate-300 px-2.5 py-1 text-xs hover:bg-slate-50">{t("advice.later")}</button>
            <button type="button" onClick={() => decide.mutate({ id: a.id, decision: "dismiss" })} className="rounded-md border border-slate-300 px-2.5 py-1 text-xs hover:bg-slate-50">{t("advice.dismiss")}</button>
          </div>
        </div>
      ))}
      {decide.error && <ErrorBox error={decide.error} />}
      {followed.length > 0 && (
        <div>
          <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{t("advice.launched")}</p>
          <ul className="space-y-1 text-sm">
            {followed.map((a) => (
              <li key={a.id}>
                {a.title} — <span className="text-slate-500">{a.aids.find((x) => x.id === a.aid)?.label ?? a.aid}</span> :{" "}
                <span className={a.effect && a.effect.now < (a.effect.before ?? 0) ? "text-emerald-700" : "text-slate-600"}>
                  {t("advice.effect", { before: pct(a.effect?.before), now: pct(a.effect?.now) })}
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
      <h1 className="text-2xl font-semibold text-slate-900">{t("nav.myClass")}</h1>
      {next.data && next.data.kind !== "done" && (
        <div className="rounded-xl border border-brand-200 bg-brand-50 p-4">
          <div className="text-xs font-semibold uppercase tracking-wide text-brand-700">{t("student.nextStep")}</div>
          <p className="mt-1 text-sm text-slate-800">{next.data.title ?? next.data.why}</p>
          {next.data.title && <p className="text-xs text-slate-600">{next.data.why}</p>}
          <Link to="/essai" className="mt-3 inline-block rounded-md bg-brand-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-700">{t("student.go")}</Link>
        </div>
      )}
      <MyGradesCard />
      {subjects.length === 0 && <p className="text-sm text-slate-500">{t("student.noClass")}</p>}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
        {subjects.map((s) => (
          <Link key={s.code} to={`/moi/dossiers/${s.code}`} className="flex flex-col items-center rounded-xl border border-slate-200 bg-white p-4 text-center shadow-sm hover:border-brand-300 hover:shadow">
            <span className="text-4xl" aria-hidden>📁</span>
            <span className="mt-2 font-semibold text-slate-900">{s.subject.label}</span>
            <span className="text-xs text-slate-500">{t("student.chapters", { count: s.chapters.length })}</span>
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
  if (!s) return <p className="text-sm text-slate-500">{t("student.folderNotFound")}</p>;
  return (
    <div className="space-y-4">
      <Link to="/moi" className="text-sm text-brand-700 hover:underline">{t("common.backTo", { label: t("nav.myClass") })}</Link>
      <h1 className="text-2xl font-semibold text-slate-900">📁 {s.subject.label}</h1>
      <p className="text-sm text-slate-500">{s.group?.label}{s.teacher ? ` · ${s.teacher}` : ""}</p>
      {s.chapters.length === 0 ? (
        <p className="text-sm text-slate-500">{t("student.noChapterYet")}</p>
      ) : (
        tree(s.chapters, s.sections ?? []).filter((g) => g.chapters.length > 0).map((g) => (
          <section key={g.section?.id ?? "racine"} className="space-y-2">
            {g.section && <h2 className="pt-2 text-lg font-semibold text-slate-800">📂 {g.section.title}</h2>}
            <ol className="space-y-2">
              {g.chapters.map((ch, i) => (
                <li key={ch.code}>
                  <Link to={`/moi/cours/${s.code}/chapitres/${ch.code}`} className="flex items-center gap-3 rounded-lg border border-slate-200 bg-white p-3 hover:border-brand-300">
                    <span className="text-sm text-slate-400">{i + 1}.</span>
                    <span className="font-medium text-brand-800">{ch.title}</span>
                  </Link>
                </li>
              ))}
            </ol>
          </section>
        ))
      )}
    </div>
  );
}

const TABS = [
  { id: "cours", label: "tab.course" },
  { id: "exercer", label: "tab.practice" },
  { id: "progression", label: "tab.progress" },
] as const;

export function StudentChapter() {
  const { courseCode, packCode } = useParams();
  // ?onglet=exercer : arrivée directe sur les exercices (bouton « S'exercer avec le tuteur » du dossier Cours).
  const [params] = useSearchParams();
  const [tab, setTab] = useState<(typeof TABS)[number]["id"]>(() => TABS.find((x) => x.id === params.get("onglet"))?.id ?? "cours");
  const prog = useQuery({ queryKey: ["progress", "me"], queryFn: () => api<StudentProgress>("/api/students/me/progress"), enabled: tab === "progression" });
  const ch = prog.data?.chapters.find((c) => c.chapter.code === packCode && c.course.code === courseCode);
  return (
    <div className="space-y-4">
      <Link to={`/moi/dossiers/${courseCode}`} className="text-sm text-brand-700 hover:underline print:hidden">{t("common.backTo", { label: t("student.theFolder") })}</Link>
      <div role="tablist" className="flex flex-wrap gap-1 border-b border-slate-200 print:hidden">
        {TABS.map((x) => (
          <button key={x.id} role="tab" aria-selected={tab === x.id} type="button" onClick={() => setTab(x.id)}
            className={`-mb-px border-b-2 px-4 py-2 text-sm ${tab === x.id ? "border-brand-600 font-medium text-brand-700" : "border-transparent text-slate-600 hover:text-slate-900"}`}>
            {t(x.label)}
          </button>
        ))}
      </div>
      {tab === "cours" && <ChapterSummaryPage />}
      {tab === "exercer" && <Exercise />}
      {tab === "progression" && (prog.isLoading ? <Loading /> : prog.error ? <ErrorBox error={prog.error} /> : ch ? <ChapterCard ch={ch} /> : <p className="text-sm text-slate-500">{t("student.noProgress")}</p>)}
    </div>
  );
}
