import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { ErrorBox, Loading, Pill } from "../components/ui";
import { fmtDate, fmtNumber, t } from "../i18n";
import { api, type NextActivity } from "../lib/api";
import { useAuth } from "../lib/auth";
import { reviewQueueKey, type ReviewQueue } from "./ReviewQueue";
import { AttendanceTile } from "./VieScolaire";
import { ChildGrades, Consent, useNotifications, useSelectedChild, type ChildOverview } from "./Family";

/* Accueil « Vie de classe » : une page d'accueil par rôle, faite de tuiles (une par rubrique du menu).
 * Les rubriques des lots suivants ont déjà leur tuile, marquée « bientôt ». */

type Tone = "blue" | "green" | "amber" | "violet" | "rose" | "slate" | "teal";
const TONE: Record<Tone, string> = {
  blue: "bg-brand-600", green: "bg-emerald-600", amber: "bg-amber-500", violet: "bg-violet-600",
  rose: "bg-rose-600", slate: "bg-slate-500", teal: "bg-teal-600",
};

function Tile({ title, icon, tone, to, children, soonLot, wide }: {
  title: string; icon: string; tone: Tone; to?: string; children?: ReactNode; soonLot?: number; wide?: boolean;
}) {
  return (
    <section className={`flex flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm ${wide ? "md:col-span-2" : ""}`}>
      <header className={`flex items-center gap-2 px-4 py-2 text-white ${TONE[tone]}`}>
        <span aria-hidden>{icon}</span>
        <h2 className="flex-1 text-sm font-semibold">{title}</h2>
        {to && !soonLot && <Link to={to} className="text-xs font-medium text-white/90 hover:underline">{t("vdc.open")} →</Link>}
      </header>
      <div className="flex-1 p-4 text-sm">
        {soonLot ? <p className="text-slate-500">{t("vdc.soonText", { lot: soonLot })}</p> : children}
      </div>
    </section>
  );
}

function Greeting({ name, sub }: { name: string; sub?: string | null }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-2">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">{t("vdc.hello", { name })}</h1>
        {sub && <p className="text-sm text-slate-500">{sub}</p>}
      </div>
      <p className="text-sm text-slate-500">{fmtDate(new Date(), { dateStyle: "full" })}</p>
    </div>
  );
}

function LatestNotifications({ studentId, limit = 4 }: { studentId?: string; limit?: number }) {
  const q = useNotifications();
  if (q.isLoading) return <p className="text-slate-400">{t("common.loading")}</p>;
  const items = (q.data?.items ?? []).filter((n) => !studentId || !n.student_id || n.student_id === studentId).slice(0, limit);
  if (items.length === 0) return <p className="text-slate-500">{t("notif.none")}</p>;
  return (
    <ul className="divide-y divide-slate-100">
      {items.map((n) => (
        <li key={n.id} className="py-1.5">
          <Link to={n.link || "/notifications"} className="block hover:underline">
            <span className={n.read ? "text-slate-600" : "font-semibold text-slate-900"}>{n.title}</span>
            <span className="ms-2 text-xs text-slate-400">{fmtDate(n.at)}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

type MyGrades = { max: number; pass_mark: number; grades: { id: string; source: string; name: string; course: string | null; score: number; at: string | null; below: boolean; done: boolean }[] };
const note = (s: number, max: number) => `${fmtNumber(s)}/${fmtNumber(max)}`;

function StudentGradesList({ limit }: { limit?: number }) {
  const q = useQuery({ queryKey: ["grades", "me"], queryFn: () => api<MyGrades>("/api/grades/me"), retry: false });
  if (q.isLoading) return <p className="text-slate-400">{t("common.loading")}</p>;
  const g = q.data;
  if (!g || g.grades.length === 0) return <p className="text-slate-500">{t("family.noGrades")}</p>;
  return (
    <ul className="divide-y divide-slate-100">
      {(limit ? g.grades.slice(0, limit) : g.grades).map((x) => (
        <li key={x.source + x.id} className="flex items-start justify-between gap-3 py-2">
          <div className="min-w-0">
            <p className="truncate font-medium text-slate-900" title={x.name}>{x.name}</p>
            <p className="text-xs text-slate-500"><bdi>{x.source === "exam" ? t("grades.mock") : x.course}</bdi>{x.at && <> · <bdi>{fmtDate(x.at)}</bdi></>}</p>
            {x.below && x.source !== "exam" && !x.done && <Link to={`/moi/notes/${x.id}`} className="mt-1 inline-block rounded-md bg-brand-600 px-2 py-0.5 text-xs font-medium text-white hover:bg-brand-700">{t("grades.rework")}</Link>}
          </div>
          <span className={`shrink-0 text-base font-semibold ${x.below ? "text-rose-700" : "text-emerald-700"}`}>{note(x.score, g.max)}</span>
        </li>
      ))}
    </ul>
  );
}

function NextStep() {
  const next = useQuery({ queryKey: ["next"], queryFn: () => api<NextActivity>("/api/students/me/next"), retry: false });
  if (!next.data) return <p className="text-slate-400">{t("common.loading")}</p>;
  if (next.data.kind === "done") return <p className="text-slate-600">{next.data.why}</p>;
  return (
    <div>
      <p className="font-medium text-slate-900">{next.data.title ?? next.data.why}</p>
      {next.data.title && <p className="text-xs text-slate-500">{next.data.why}</p>}
      <Link to="/essai" className="mt-3 inline-block rounded-md bg-brand-600 px-3 py-1.5 font-medium text-white hover:bg-brand-700">{t("student.go")}</Link>
    </div>
  );
}

/* ------------------------------------------------------------------ par rôle */
function StudentHome() {
  const { user } = useAuth();
  return (
    <>
      <Greeting name={user!.display_name} sub={user!.institution} />
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <Tile title={t("vdc.tile.lastGrades")} icon="📊" tone="blue" to="/notes"><StudentGradesList limit={4} /></Tile>
        <Tile title={t("vdc.tile.homework")} icon="📘" tone="green" soonLot={3} />
        <Tile title={t("vdc.tile.neorys")} icon="🧭" tone="violet" to="/moi"><NextStep /></Tile>
        <Tile title={t("vdc.module.attendance")} icon="🗓️" tone="amber" to="/vie-scolaire"><AttendanceTile /></Tile>
        <Tile title={t("vdc.module.messages")} icon="✉️" tone="teal" soonLot={4} />
        <Tile title={t("notif.title")} icon="🔔" tone="slate" to="/notifications"><LatestNotifications /></Tile>
      </div>
    </>
  );
}

function Revision({ id }: { id: string }) {
  const q = useQuery({ queryKey: ["parent", "child", id], queryFn: () => api<ChildOverview>(`/api/parent/children/${id}`) });
  const rows = (q.data?.grades ?? []).filter((g) => g.remediation);
  if (q.isLoading) return <p className="text-slate-400">{t("common.loading")}</p>;
  if (rows.length === 0) return <p className="text-slate-500">{t("vdc.noRevision")}</p>;
  return (
    <ul className="space-y-2">
      {rows.slice(0, 4).map((g) => {
        const r = g.remediation!;
        const p = r.progress;
        return (
          <li key={g.id}>
            <p className="truncate font-medium text-slate-900">{g.name}</p>
            {r.done ? (
              <Pill cls="bg-emerald-50 text-emerald-800 ring-emerald-200">{t("family.remediation.done")}</Pill>
            ) : p && p.total > 0 ? (
              <div className="mt-1 flex items-center gap-2">
                <div className="h-2 flex-1 overflow-hidden rounded-full bg-slate-100"><div className="h-full bg-violet-600" style={{ width: `${Math.round((100 * p.done) / p.total)}%` }} /></div>
                <span className="text-xs text-slate-600">{fmtNumber(p.done)}/{fmtNumber(p.total)}</span>
              </div>
            ) : (
              <Pill cls="bg-amber-50 text-amber-800 ring-amber-200">{t("family.remediation.proposed")}</Pill>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function ParentHome() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const child = useSelectedChild();
  if (!child) return (<><Greeting name={user!.display_name} /><p className="text-sm text-slate-500">{t("family.noChild")}</p></>);
  return (
    <>
      <Greeting name={user!.display_name} sub={t("vdc.followChild", { name: child.display_name, class: child.groups })} />
      {!child.consent ? (
        <Consent child={child} onDone={() => void qc.invalidateQueries({ queryKey: ["parent"] })} />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          <Tile title={t("vdc.tile.lastGrades")} icon="📊" tone="blue" to="/notes" wide><ChildGrades id={child.id} compact /></Tile>
          <Tile title={t("vdc.tile.revision")} icon="🧭" tone="violet" to={`/famille/enfants/${child.id}`}><Revision id={child.id} /></Tile>
          <Tile title={t("vdc.tile.homework")} icon="📘" tone="green" soonLot={3} />
          <Tile title={t("vdc.module.attendance")} icon="🗓️" tone="amber" to="/vie-scolaire"><AttendanceTile childId={child.id} /></Tile>
          <Tile title={t("notif.title")} icon="🔔" tone="slate" to="/notifications"><LatestNotifications studentId={child.id} /></Tile>
        </div>
      )}
    </>
  );
}

type CourseCard = { code: string; label: string; students: number };
type CourseItems = { max: number; pass_mark: number; items: { id: string; name: string; average: number | null; below: number; count: number; done: number }[] };

function StaffHome() {
  const { user } = useAuth();
  const courses = user!.courses;
  const course = courses[0]?.code;
  const home = useQuery({ queryKey: ["home"], queryFn: () => api<{ classes?: CourseCard[] }>("/api/home") });
  const items = useQuery({ queryKey: ["grades", "course", course], queryFn: () => api<CourseItems>(`/api/grades/courses/${course}`), enabled: !!course, retry: false });
  const queue = useQuery({ queryKey: reviewQueueKey(course), queryFn: () => api<ReviewQueue>(`/api/courses/${course}/review-queue`), enabled: !!course });
  const school = useQuery({ queryKey: ["school"], queryFn: () => api<{ users: { role: string }[]; groups: unknown[] }>("/api/administration"), enabled: user!.role === "admin", retry: false });
  const cards = home.data?.classes ?? courses.map((c) => ({ ...c, students: 0 }));
  const count = (r: string) => school.data?.users.filter((u) => u.role === r).length ?? 0;
  return (
    <>
      <Greeting name={user!.display_name} sub={user!.institution} />
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {user!.role === "admin" && (
          <Tile title={t("vdc.tile.school")} icon="🏛️" tone="slate" to="/etablissement">
            {school.data ? (
              <dl className="grid grid-cols-2 gap-2">
                {([["student", "admin.roles.student"], ["teacher", "admin.roles.teacher"], ["parent", "admin.roles.parent"]] as const).map(([r, k]) => (
                  <div key={r} className="rounded-md bg-slate-50 p-2"><dt className="text-xs text-slate-500">{t(k)}</dt><dd className="text-lg font-semibold">{fmtNumber(count(r))}</dd></div>
                ))}
                <div className="rounded-md bg-slate-50 p-2"><dt className="text-xs text-slate-500">{t("admin.classes")}</dt><dd className="text-lg font-semibold">{fmtNumber(school.data.groups.length)}</dd></div>
              </dl>
            ) : <p className="text-slate-400">{t("common.loading")}</p>}
          </Tile>
        )}
        <Tile title={t("nav.myClasses")} icon="🏫" tone="blue" to="/mes-classes">
          {cards.length === 0 ? <p className="text-slate-500">{t("vdc.noClass")}</p> : (
            <ul className="divide-y divide-slate-100">
              {cards.slice(0, 6).map((c) => (
                <li key={c.code} className="flex items-center justify-between py-1.5">
                  <Link to={`/cours/${c.code}`} className="truncate text-brand-700 hover:underline">{c.label}</Link>
                  {!!c.students && <span className="text-xs text-slate-500">{t("admin.students", { count: c.students })}</span>}
                </li>
              ))}
            </ul>
          )}
        </Tile>
        <Tile title={t("vdc.tile.tests")} icon="📊" tone="green" to={course ? `/cours/${course}` : undefined}>
          {!items.data || items.data.items.length === 0 ? <p className="text-slate-500">{t("vdc.noTests")}</p> : (
            <ul className="divide-y divide-slate-100">
              {items.data.items.slice(0, 4).map((i) => (
                <li key={i.id} className="py-1.5">
                  <p className="truncate font-medium text-slate-900">{i.name}</p>
                  <p className="text-xs text-slate-500">
                    {t("vdc.testLine", { avg: i.average != null ? note(i.average, items.data!.max) : "—", below: i.below, done: i.done })}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Tile>
        <Tile title={t("vdc.tile.toValidate")} icon="✅" tone="amber" to={course ? `/cours/${course}/a-valider` : undefined}>
          <p className="text-3xl font-semibold text-slate-900">{fmtNumber(queue.data?.counts.total ?? 0)}</p>
          <p className="text-xs text-slate-500">{t("vdc.toValidateHint")}</p>
        </Tile>
        {user!.role === "admin" ? (
          <Tile title={t("vdc.module.attendance")} icon="🗓️" tone="amber" to="/vie-scolaire"><p className="text-slate-600">{t("att.tileOffice")}</p></Tile>
        ) : (
          <Tile title={t("att.takeCall")} icon="📝" tone="amber" to="/appel"><p className="text-slate-600">{t("att.tileStaff")}</p></Tile>
        )}
        <Tile title={t("vdc.tile.homework")} icon="📘" tone="teal" soonLot={3} />
        <Tile title={t("vdc.module.messages")} icon="✉️" tone="violet" soonLot={4} />
        <Tile title={t("notif.title")} icon="🔔" tone="slate" to="/notifications"><LatestNotifications /></Tile>
      </div>
    </>
  );
}

export function VieDeClasseHome() {
  const { user } = useAuth();
  if (!user) return <Loading />;
  if (user.role === "parent") return <ParentHome />;
  if (user.role === "student") return <StudentHome />;
  return <StaffHome />;
}

const SOON_LOT: Record<string, number> = { homework: 3, documents: 3, messages: 4, timetable: 5 };

export function SoonPage() {
  const { module = "" } = useParams();
  if (!(module in SOON_LOT)) return <ErrorBox error={t("vdc.unknown")} />;
  return (
    <div className="max-w-xl rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
      <h1 className="text-xl font-semibold text-slate-900">{t(`vdc.module.${module}`)}</h1>
      <p className="mt-2 text-sm text-slate-600">{t(`vdc.soonAbout.${module}`)}</p>
      <p className="mt-3 text-sm text-slate-500">{t("vdc.soonText", { lot: SOON_LOT[module] })}</p>
      <Link to="/accueil" className="mt-4 inline-block text-sm text-brand-700 hover:underline">← {t("vdc.home")}</Link>
    </div>
  );
}
