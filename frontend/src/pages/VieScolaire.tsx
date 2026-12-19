import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, Navigate, useParams, useSearchParams } from "react-router-dom";
import { ErrorBox, Loading, Pill } from "../components/ui";
import { fmtDate, fmtNumber, t } from "../i18n";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Consent, useChildren, useSelectedChild } from "./Family";

/* Absences et retards (espace Vie de classe).
 * - Professeur : « Faire l'appel » d'une classe pour un cours (jour + heure). Les parents sont prévenus aussitôt.
 * - Parent : absences et retards de l'enfant, justification (motif + message).
 * - Élève : ses absences et retards.
 * - Vie scolaire : absences du jour, justifications à accepter ou refuser, et l'appel de n'importe quelle classe. */

type Status = "present" | "absent" | "late";
type Justif = "none" | "pending" | "accepted" | "refused";

interface Item {
  id: string; day: string; slot: string; subject: string; course: string; status: Status; late_minutes: number | null;
  justification: Justif; reason: string | null; comment: string | null; review_comment: string | null;
}
interface History {
  items: Item[]; reasons: string[];
  summary: { absences: number; lates: number; to_justify: number; pending: number };
  display_name?: string; groups?: string;
}
interface CallCourse { code: string; label: string; subject: string; group: string; teacher: string | null }
interface Sheet {
  course: CallCourse; day: string; slot: string; taken: boolean; taken_at: string | null; today: string; can_edit: boolean;
  students: { id: string; display_name: string; status: Status; late_minutes: number | null; justification: Justif }[];
  recent: { day: string; slot: string; absent: number; late: number }[];
  report?: { absent: number; late: number; notified: number; sms: number };
}
interface Row extends Item { student_id: string; student: string; group: string; justified_by: string | null; justified_at: string | null }
interface School { day: string; today: string; calls: number; of_day: Row[]; pending: Row[]; reasons: string[] }

const day = (d: string) => fmtDate(`${d}T12:00:00`, { weekday: "short", day: "numeric", month: "short" });

const JUSTIF_CLS: Record<Justif, string> = {
  none: "bg-rose-50 text-rose-700 ring-rose-200",
  pending: "bg-amber-50 text-amber-800 ring-amber-200",
  accepted: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  refused: "bg-slate-100 text-slate-700 ring-slate-300",
};

function StatusLabel({ i }: { i: Pick<Item, "status" | "late_minutes"> }) {
  if (i.status === "absent") return <span className="font-medium text-rose-700">{t("att.status.absent")}</span>;
  return (
    <span className="font-medium text-amber-700">
      {t("att.status.late")}{i.late_minutes ? ` · ${t("att.minutes", { n: i.late_minutes })}` : ""}
    </span>
  );
}

function JustifPill({ j }: { j: Justif }) {
  return <Pill cls={JUSTIF_CLS[j]}>{t(`att.justif.${j}`)}</Pill>;
}

function Summary({ s }: { s: History["summary"] }) {
  const cells: [string, number, string][] = [
    ["att.sum.absences", s.absences, "text-rose-700"],
    ["att.sum.lates", s.lates, "text-amber-700"],
    ["att.sum.toJustify", s.to_justify, "text-slate-900"],
    ["att.sum.pending", s.pending, "text-slate-900"],
  ];
  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      {cells.map(([k, n, cls]) => (
        <div key={k} className="rounded-lg border border-slate-200 bg-white p-3 shadow-sm">
          <dt className="text-xs text-slate-500">{t(k)}</dt>
          <dd className={`text-2xl font-semibold ${cls}`}>{fmtNumber(n)}</dd>
        </div>
      ))}
    </dl>
  );
}

/* ------------------------------------------------------------------ parent : justifier */
function JustifyForm({ item, reasons, onDone }: { item: Item; reasons: string[]; onDone: () => void }) {
  const [reason, setReason] = useState(item.reason ?? reasons[0]);
  const [comment, setComment] = useState(item.comment ?? "");
  const m = useMutation({
    mutationFn: () => api(`/api/attendance/records/${item.id}/justify`, { method: "POST", body: JSON.stringify({ reason, comment }) }),
    onSuccess: onDone,
  });
  return (
    <form className="mt-2 space-y-2 rounded-md bg-slate-50 p-3" onSubmit={(e) => { e.preventDefault(); m.mutate(); }}>
      <label className="block text-xs font-medium text-slate-600">
        {t("att.reason")}
        <select value={reason} onChange={(e) => setReason(e.target.value)} className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm">
          {reasons.map((r) => <option key={r} value={r}>{t(`att.reason.${r}`)}</option>)}
        </select>
      </label>
      <label className="block text-xs font-medium text-slate-600">
        {t("att.comment")}
        <textarea value={comment} onChange={(e) => setComment(e.target.value)} maxLength={1000} rows={2} placeholder={t("att.commentHint")} className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm" />
      </label>
      {m.error != null && <ErrorBox error={m.error} />}
      <button type="submit" disabled={m.isPending} className="rounded-md bg-brand-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50">
        {m.isPending ? t("common.loading") : t("att.send")}
      </button>
    </form>
  );
}

function HistoryList({ h, canJustify, onChange }: { h: History; canJustify?: boolean; onChange?: () => void }) {
  const [open, setOpen] = useState<string | null>(null);
  if (h.items.length === 0) return <p className="rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-500">{t("att.none")}</p>;
  return (
    <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white shadow-sm">
      {h.items.map((i) => (
        <li key={i.id} className="p-3 text-sm">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="w-28 shrink-0 font-medium text-slate-900">{day(i.day)}</span>
            <span className="text-slate-500" dir="ltr">{i.slot}</span>
            <span className="text-slate-700">{i.subject}</span>
            <StatusLabel i={i} />
            <span className="ms-auto"><JustifPill j={i.justification} /></span>
          </div>
          {(i.reason || i.comment || i.review_comment) && (
            <p className="mt-1 text-xs text-slate-500">
              {i.reason && <>{t(`att.reason.${i.reason}`)}</>}
              {i.comment && <> · « <bdi>{i.comment}</bdi> »</>}
              {i.review_comment && <> · {t("att.office")} : <bdi>{i.review_comment}</bdi></>}
            </p>
          )}
          {canJustify && i.justification !== "accepted" && (
            open === i.id ? (
              <JustifyForm item={i} reasons={h.reasons} onDone={() => { setOpen(null); onChange?.(); }} />
            ) : (
              <button type="button" onClick={() => setOpen(i.id)} className="mt-2 rounded-md border border-brand-300 bg-white px-3 py-1 text-xs font-medium text-brand-700 hover:bg-brand-50">
                {i.justification === "pending" ? t("att.edit") : t("att.justify")}
              </button>
            )
          )}
        </li>
      ))}
    </ul>
  );
}

function ParentAttendance() {
  const qc = useQueryClient();
  const [params] = useSearchParams();
  const kids = useChildren();
  const wanted = params.get("enfant");
  useEffect(() => {
    if (wanted && kids.data?.children.some((c) => c.id === wanted) && localStorage.getItem("neorys.child") !== wanted) {
      localStorage.setItem("neorys.child", wanted);
      window.dispatchEvent(new Event("neorys-child"));
    }
  }, [wanted, kids.data]);
  const child = useSelectedChild();
  const q = useQuery({ queryKey: ["parent", "attendance", child?.id], queryFn: () => api<History>(`/api/attendance/children/${child!.id}`), enabled: !!child?.consent });
  if (kids.isLoading) return <Loading />;
  if (!child) return <p className="text-sm text-slate-500">{t("family.noChild")}</p>;
  if (!child.consent) return <Consent child={child} onDone={() => qc.invalidateQueries({ queryKey: ["parent"] })} />;
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const h = q.data!;
  return (
    <>
      <p className="text-sm text-slate-600">{t("vdc.followChild", { name: h.display_name ?? child.display_name, class: h.groups ?? child.groups })}</p>
      <Summary s={h.summary} />
      <p className="text-sm text-slate-600">{t("att.parentIntro")}</p>
      <HistoryList h={h} canJustify onChange={() => void qc.invalidateQueries({ queryKey: ["parent", "attendance"] })} />
    </>
  );
}

function StudentAttendance() {
  const q = useQuery({ queryKey: ["attendance", "me"], queryFn: () => api<History>("/api/attendance/me") });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  return (
    <>
      <Summary s={q.data!.summary} />
      <p className="text-sm text-slate-600">{t("att.studentIntro")}</p>
      <HistoryList h={q.data!} />
    </>
  );
}

/* ------------------------------------------------------------------ vie scolaire */
function ReviewButtons({ row, reasons, onDone }: { row: Row; reasons: string[]; onDone: () => void }) {
  const [comment, setComment] = useState("");
  const [reason, setReason] = useState(row.reason ?? reasons[0]);
  const m = useMutation({
    mutationFn: (decision: "accepted" | "refused") => api(`/api/attendance/records/${row.id}/review`, {
      method: "POST", body: JSON.stringify({ decision, comment, reason: row.justification === "pending" ? undefined : reason }),
    }),
    onSuccess: onDone,
  });
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2">
      {row.justification !== "pending" && (
        <select value={reason} onChange={(e) => setReason(e.target.value)} aria-label={t("att.reason")} className="rounded-md border border-slate-300 bg-white px-2 py-1 text-xs">
          {reasons.map((r) => <option key={r} value={r}>{t(`att.reason.${r}`)}</option>)}
        </select>
      )}
      <input value={comment} onChange={(e) => setComment(e.target.value)} maxLength={1000} placeholder={t("att.reviewComment")} className="min-w-0 flex-1 rounded-md border border-slate-300 px-2 py-1 text-xs" />
      <button type="button" disabled={m.isPending} onClick={() => m.mutate("accepted")} className="rounded-md bg-emerald-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-emerald-700 disabled:opacity-50">✓ {t("att.accept")}</button>
      <button type="button" disabled={m.isPending} onClick={() => m.mutate("refused")} className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50">{t("att.refuse")}</button>
      {m.error != null && <ErrorBox error={m.error} />}
    </div>
  );
}

function OfficeRow({ r, reasons, onDone, showDay }: { r: Row; reasons: string[]; onDone: () => void; showDay?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="p-3 text-sm">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <bdi className="font-medium text-slate-900">{r.student}</bdi>
        <span className="text-slate-500">{r.group}</span>
        {showDay && <span className="text-slate-700">{day(r.day)}</span>}
        <span className="text-slate-500" dir="ltr">{r.slot}</span>
        <span className="text-slate-700">{r.subject}</span>
        <StatusLabel i={r} />
        <span className="ms-auto"><JustifPill j={r.justification} /></span>
      </div>
      {r.justification === "pending" && (
        <p className="mt-1 text-xs text-slate-600">
          {r.reason && <strong>{t(`att.reason.${r.reason}`)}</strong>}
          {r.comment && <> · « <bdi>{r.comment}</bdi> »</>}
          {r.justified_by && <> · <bdi>{r.justified_by}</bdi></>}
        </p>
      )}
      {r.justification === "pending" ? (
        <ReviewButtons row={r} reasons={reasons} onDone={onDone} />
      ) : r.justification !== "accepted" && (open ? <ReviewButtons row={r} reasons={reasons} onDone={onDone} /> : (
        <button type="button" onClick={() => setOpen(true)} className="mt-2 text-xs font-medium text-brand-700 hover:underline">{t("att.officeJustify")}</button>
      ))}
    </li>
  );
}

function SchoolOffice() {
  const qc = useQueryClient();
  const [d, setD] = useState("");
  const q = useQuery({ queryKey: ["attendance", "school", d], queryFn: () => api<School>(`/api/attendance/school${d ? `?day=${d}` : ""}`) });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const s = q.data!;
  const done = () => void qc.invalidateQueries({ queryKey: ["attendance", "school"] });
  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <Link to="/appel" className="rounded-md bg-brand-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-700">📝 {t("att.takeCall")}</Link>
        <p className="text-sm text-slate-500">{t("att.officeIntro")}</p>
      </div>
      <section className="space-y-2">
        <h2 className="text-lg font-semibold text-slate-900">{t("att.pending")} <span className="text-sm font-normal text-slate-500">({fmtNumber(s.pending.length)})</span></h2>
        {s.pending.length === 0 ? <p className="rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-500">{t("att.noPending")}</p> : (
          <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white shadow-sm">
            {s.pending.map((r) => <OfficeRow key={r.id} r={r} reasons={s.reasons} onDone={done} showDay />)}
          </ul>
        )}
      </section>
      <section className="space-y-2">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="text-lg font-semibold text-slate-900">{t("att.ofDay")}</h2>
          <input type="date" value={d || s.day} max={s.today} onChange={(e) => setD(e.target.value)} aria-label={t("att.day")} className="rounded-md border border-slate-300 px-2 py-1 text-sm" />
          <span className="text-sm text-slate-500">{t("att.callsTaken", { count: s.calls })}</span>
        </div>
        {s.of_day.length === 0 ? <p className="rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-500">{t("att.noneOfDay")}</p> : (
          <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white shadow-sm">
            {s.of_day.map((r) => <OfficeRow key={r.id} r={r} reasons={s.reasons} onDone={done} />)}
          </ul>
        )}
      </section>
    </>
  );
}

export function AttendancePage() {
  const { user } = useAuth();
  if (!user) return <Loading />;
  if (user.role === "teacher") return <Navigate to="/appel" replace />;
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold text-slate-900">{t("vdc.module.attendance")}</h1>
      {user.role === "parent" ? <ParentAttendance /> : user.role === "student" ? <StudentAttendance /> : <SchoolOffice />}
    </div>
  );
}

/* ------------------------------------------------------------------ professeur : l'appel */
export function CallListPage() {
  const q = useQuery({ queryKey: ["attendance", "courses"], queryFn: () => api<{ courses: CallCourse[]; today: string }>("/api/attendance/courses") });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const { courses } = q.data!;
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold text-slate-900">{t("att.takeCall")}</h1>
      <p className="text-sm text-slate-600">{t("att.callIntro")}</p>
      {courses.length === 0 && <p className="text-sm text-slate-500">{t("vdc.noClass")}</p>}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {courses.map((c) => (
          <Link key={c.code} to={`/appel/${c.code}`} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm hover:border-brand-300 hover:shadow">
            <p className="text-lg font-semibold text-slate-900">{c.group}</p>
            <p className="text-sm text-slate-700">{c.subject}</p>
            {c.teacher && <p className="text-xs text-slate-500"><bdi>{c.teacher}</bdi></p>}
          </Link>
        ))}
      </div>
    </div>
  );
}

const nowSlot = () => `${String(new Date().getHours()).padStart(2, "0")}:00`;
const localToday = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

type Mark = { status: Status; late_minutes: number | null };

export function CallSheetPage() {
  const { courseCode = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const d = params.get("jour") ?? localToday();
  const slot = params.get("heure") ?? nowSlot();
  const qc = useQueryClient();
  const key = ["attendance", "call", courseCode, d, slot];
  const q = useQuery({ queryKey: key, queryFn: () => api<Sheet>(`/api/attendance/courses/${courseCode}?day=${d}&slot=${encodeURIComponent(slot)}`), retry: false });
  const [marks, setMarks] = useState<Record<string, Mark>>({});
  const [saved, setSaved] = useState<Sheet["report"] | null>(null);
  useEffect(() => {
    if (q.data) setMarks(Object.fromEntries(q.data.students.map((s) => [s.id, { status: s.status, late_minutes: s.late_minutes }])));
  }, [q.data]);
  const m = useMutation({
    mutationFn: () => api<Sheet>(`/api/attendance/courses/${courseCode}`, {
      method: "PUT",
      body: JSON.stringify({ day: d, slot, entries: Object.entries(marks).filter(([, v]) => v.status !== "present").map(([student_id, v]) => ({ student_id, ...v })) }),
    }),
    onSuccess: (data) => { setSaved(data.report ?? null); qc.setQueryData(key, data); },
  });
  const go = (k: "jour" | "heure", v: string) => { setSaved(null); const p = new URLSearchParams(params); p.set("jour", d); p.set("heure", slot); p.set(k, v); setParams(p, { replace: true }); };
  const set = (id: string, patch: Partial<Mark>) => { setSaved(null); setMarks((x) => ({ ...x, [id]: { ...x[id], ...patch } })); };
  const sheet = q.data;
  const count = (st: Status) => Object.values(marks).filter((v) => v.status === st).length;
  const btn = (active: boolean, cls: string) => `rounded-md px-2.5 py-1 text-xs font-medium ring-1 ${active ? cls : "bg-white text-slate-600 ring-slate-300 hover:bg-slate-50"}`;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-sm"><Link to="/appel" className="text-brand-700 hover:underline">{t("att.takeCall")}</Link><span className="text-slate-400">/</span><span>{sheet ? `${sheet.course.group} · ${sheet.course.subject}` : courseCode}</span></div>
      <h1 className="text-2xl font-semibold text-slate-900">{sheet ? `${sheet.course.group} · ${sheet.course.subject}` : t("att.takeCall")}</h1>
      <div className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-200 bg-white p-3 shadow-sm">
        <label className="text-xs font-medium text-slate-600">{t("att.day")}
          <input type="date" value={d} max={sheet?.today} onChange={(e) => e.target.value && go("jour", e.target.value)} className="mt-1 block rounded-md border border-slate-300 px-2 py-1 text-sm" />
        </label>
        <label className="text-xs font-medium text-slate-600">{t("att.slot")}
          <input type="time" step={300} value={slot} onChange={(e) => e.target.value && go("heure", e.target.value)} className="mt-1 block rounded-md border border-slate-300 px-2 py-1 text-sm" dir="ltr" />
        </label>
        {sheet && <span className="pb-1 text-xs text-slate-500">{sheet.taken ? t("att.takenAt", { at: fmtDate(sheet.taken_at!, { dateStyle: "short", timeStyle: "short" }) }) : t("att.notTaken")}</span>}
      </div>
      {q.isLoading && <Loading />}
      {q.error != null && <ErrorBox error={q.error} />}
      {sheet && (
        <>
          {!sheet.can_edit && <p className="rounded-md bg-amber-50 p-3 text-sm text-amber-800">{t("att.tooOld")}</p>}
          <div className="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
            <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 bg-slate-50 px-3 py-2 text-xs text-slate-600">
              <span>{t("att.counts", { present: count("present"), absent: count("absent"), late: count("late") })}</span>
              <button type="button" disabled={!sheet.can_edit} onClick={() => { setSaved(null); setMarks(Object.fromEntries(sheet.students.map((s) => [s.id, { status: "present" as Status, late_minutes: null }]))); }} className="ms-auto text-brand-700 hover:underline disabled:opacity-50">{t("att.allPresent")}</button>
            </div>
            <ul className="divide-y divide-slate-100">
              {sheet.students.map((s) => {
                const v = marks[s.id] ?? { status: "present", late_minutes: null };
                return (
                  <li key={s.id} className={`flex flex-wrap items-center gap-2 px-3 py-2 text-sm ${v.status === "absent" ? "bg-rose-50/60" : v.status === "late" ? "bg-amber-50/60" : ""}`}>
                    <bdi className="min-w-40 flex-1 font-medium text-slate-900">{s.display_name}</bdi>
                    {s.justification !== "none" && <JustifPill j={s.justification} />}
                    <div className="flex gap-1" role="group" aria-label={s.display_name}>
                      <button type="button" disabled={!sheet.can_edit} aria-pressed={v.status === "present"} onClick={() => set(s.id, { status: "present", late_minutes: null })} className={btn(v.status === "present", "bg-emerald-600 text-white ring-emerald-600")}>{t("att.status.present")}</button>
                      <button type="button" disabled={!sheet.can_edit} aria-pressed={v.status === "absent"} onClick={() => set(s.id, { status: "absent", late_minutes: null })} className={btn(v.status === "absent", "bg-rose-600 text-white ring-rose-600")}>{t("att.status.absent")}</button>
                      <button type="button" disabled={!sheet.can_edit} aria-pressed={v.status === "late"} onClick={() => set(s.id, { status: "late" })} className={btn(v.status === "late", "bg-amber-500 text-white ring-amber-500")}>{t("att.status.late")}</button>
                    </div>
                    {v.status === "late" && (
                      <label className="flex items-center gap-1 text-xs text-slate-600">
                        <input type="number" min={1} max={240} value={v.late_minutes ?? ""} onChange={(e) => set(s.id, { late_minutes: e.target.value ? Number(e.target.value) : null })} className="w-16 rounded-md border border-slate-300 px-1.5 py-0.5 text-sm" dir="ltr" />
                        {t("att.min")}
                      </label>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <button type="button" disabled={!sheet.can_edit || m.isPending} onClick={() => m.mutate()} className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50">
              {m.isPending ? t("common.loading") : sheet.taken ? t("att.saveAgain") : t("att.save")}
            </button>
            {saved && <span className="text-sm text-emerald-700">✓ {t("att.saved", { notified: saved.notified })}{saved.sms ? ` · ${t("att.smsSent", { count: saved.sms })}` : ""}</span>}
            {m.error != null && <ErrorBox error={m.error} />}
          </div>
          <p className="text-xs text-slate-500">{t("att.callHint")}</p>
          {sheet.recent.length > 0 && (
            <section className="space-y-1">
              <h2 className="text-sm font-semibold text-slate-700">{t("att.recent")}</h2>
              <ul className="flex flex-wrap gap-2">
                {sheet.recent.map((r) => (
                  <li key={r.day + r.slot}>
                    <Link to={`/appel/${courseCode}?jour=${r.day}&heure=${r.slot}`} className={`block rounded-md border px-2 py-1 text-xs ${r.day === d && r.slot === slot ? "border-brand-400 bg-brand-50" : "border-slate-200 bg-white hover:bg-slate-50"}`}>
                      {day(r.day)} <span dir="ltr">{r.slot}</span> · {t("att.recentLine", { absent: r.absent, late: r.late })}
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ tuile de l'accueil */
export function AttendanceTile({ childId }: { childId?: string }) {
  const q = useQuery({
    queryKey: childId ? ["parent", "attendance", childId] : ["attendance", "me"],
    queryFn: () => api<History>(childId ? `/api/attendance/children/${childId}` : "/api/attendance/me"),
  });
  if (q.isLoading) return <p className="text-slate-400">{t("common.loading")}</p>;
  if (q.error || !q.data) return <p className="text-slate-500">{t("att.none")}</p>;
  const { summary, items } = q.data;
  return (
    <div className="space-y-2">
      <p className="text-slate-700">{t("att.tileLine", { absences: summary.absences, lates: summary.lates })}</p>
      {childId && summary.to_justify > 0 && <p className="font-medium text-rose-700">{t("att.tileToJustify", { count: summary.to_justify })}</p>}
      <ul className="space-y-1">
        {items.slice(0, 3).map((i) => (
          <li key={i.id} className="flex items-center gap-2 text-xs"><span className="w-20 shrink-0 text-slate-500">{day(i.day)}</span><StatusLabel i={i} /><span className="ms-auto"><JustifPill j={i.justification} /></span></li>
        ))}
      </ul>
    </div>
  );
}
