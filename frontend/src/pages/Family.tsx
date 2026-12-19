import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Card, ErrorBox, Loading, Pill } from "../components/ui";
import { fmtDate, fmtNumber, t } from "../i18n";
import { api } from "../lib/api";

/* Espace Vie de classe, lot VC1 : espace parent, notifications et compte. */

export interface Child { id: string; display_name: string; groups: string; institution: string | null; relation: string; consent: boolean; receives_grades: boolean }
interface ChildGrade {
  id: string; name: string; course: string; score: number; at: string | null; below: boolean; class_average: number | null;
  remediation: null | { done: boolean; started: boolean; progress: { done: number; total: number } | null };
}
export interface ChildOverview {
  id: string; display_name: string; groups: string; institution: string | null; consent: boolean; receives_grades: boolean;
  grades: ChildGrade[]; max: number | null; pass_mark: number | null; class_average: boolean;
}
export interface NotificationItem { id: string; kind: string; link: string; at: string; read: boolean; title: string; body: string; student_id: string | null }
export interface MyNotifications { unread: number; items: NotificationItem[]; email: boolean }

export const useChildren = (enabled = true) =>
  useQuery({ queryKey: ["parent", "children"], queryFn: () => api<{ children: Child[] }>("/api/parent/children"), enabled, staleTime: 60_000 });

/** Enfant choisi dans le menu (parent de plusieurs enfants) ; le premier par défaut. */
export function useSelectedChild(enabled = true): Child | null {
  const q = useChildren(enabled);
  const [id, setId] = useState(() => localStorage.getItem("neorys.child"));
  useEffect(() => {
    const on = () => setId(localStorage.getItem("neorys.child"));
    window.addEventListener("neorys-child", on);
    return () => window.removeEventListener("neorys-child", on);
  }, []);
  const list = q.data?.children ?? [];
  return list.find((k) => k.id === id) ?? list[0] ?? null;
}

export const notificationsKey = ["notifications"];
export const useNotifications = (enabled = true) =>
  useQuery({ queryKey: notificationsKey, queryFn: () => api<MyNotifications>("/api/notifications"), enabled, refetchInterval: 60000 });

const note = (score: number, max: number) => `${fmtNumber(score)}/${fmtNumber(max)}`;

export function Consent({ child, onDone }: { child: { id: string; display_name: string }; onDone: () => void }) {
  const [ok, setOk] = useState(false);
  const m = useMutation({ mutationFn: () => api(`/api/parent/children/${child.id}/consent`, { method: "POST" }), onSuccess: onDone });
  return (
    <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
      <p className="font-medium">{t("family.consent.title", { name: child.display_name })}</p>
      <p className="mt-1">{t("family.consent.text")}</p>
      <label className="mt-3 flex items-start gap-2">
        <input type="checkbox" className="mt-1" checked={ok} onChange={(e) => setOk(e.target.checked)} />
        <span>{t("family.consent.check")}</span>
      </label>
      <button type="button" disabled={!ok || m.isPending} onClick={() => m.mutate()} className="mt-3 rounded-md bg-brand-600 px-3 py-1.5 font-medium text-white hover:bg-brand-700 disabled:opacity-50">
        {t("family.consent.accept")}
      </button>
      {m.error && <ErrorBox error={m.error} />}
    </div>
  );
}

export function FamilyHome() {
  const qc = useQueryClient();
  const q = useChildren();
  if (q.isLoading) return <Loading />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  const kids = q.data.children;
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold text-slate-900">{t("family.title")}</h1>
      {kids.length === 0 && <p className="text-sm text-slate-500">{t("family.noChild")}</p>}
      <div className="grid gap-4 md:grid-cols-2">
        {kids.map((k) => (
          <Card key={k.id} className="min-w-0" title={k.display_name} actions={<bdi className="text-xs text-slate-500">{[k.groups, k.institution].filter(Boolean).join(" · ")}</bdi>}>
            {k.consent ? (
              <ChildGrades id={k.id} compact />
            ) : (
              <Consent child={k} onDone={() => void qc.invalidateQueries({ queryKey: ["parent"] })} />
            )}
          </Card>
        ))}
      </div>
      <NotificationList limit={5} />
    </div>
  );
}

function Remediation({ r }: { r: NonNullable<ChildGrade["remediation"]> }) {
  if (r.done) return <Pill cls="bg-emerald-50 text-emerald-800 ring-emerald-200">{t("family.remediation.done")}</Pill>;
  const p = r.progress;
  return (
    <Pill cls="bg-amber-50 text-amber-800 ring-amber-200">
      {p && p.total > 0 ? t("family.remediation.progress", { done: p.done, total: p.total }) : t("family.remediation.proposed")}
    </Pill>
  );
}

export function ChildGrades({ id, compact = false }: { id: string; compact?: boolean }) {
  const q = useQuery({ queryKey: ["parent", "child", id], queryFn: () => api<ChildOverview>(`/api/parent/children/${id}`) });
  if (q.isLoading) return <Loading />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  const c = q.data;
  if (!c.receives_grades) return <p className="text-sm text-slate-500">{t("family.noGradesAccess")}</p>;
  if (c.grades.length === 0) return <p className="text-sm text-slate-500">{t("family.noGrades")}</p>;
  const list = compact ? c.grades.slice(0, 4) : c.grades;
  return (
    <div className="min-w-0">
      <table className="w-full table-fixed text-sm">
        <colgroup><col /><col className="w-20" />{c.class_average && <col className="w-24" />}</colgroup>
        <thead>
          <tr className="text-start text-xs text-slate-500">
            <th className="pb-1 text-start font-medium">{t("family.col.test")}</th>
            <th className="pb-1 ps-4 text-end font-medium">{t("family.col.mark")}</th>
            {c.class_average && <th className="pb-1 ps-4 text-end font-medium">{t("family.col.classAverage")}</th>}
          </tr>
        </thead>
        <tbody>
          {list.map((g) => (
            <tr key={g.id} className="border-t border-slate-100 align-top">
              <td className="py-2 pe-2">
                <div className="break-words font-medium text-slate-900">{g.name}</div>
                <div className="text-xs text-slate-500"><bdi>{g.course}</bdi>{g.at && <> · <bdi>{fmtDate(g.at)}</bdi></>}</div>
                {g.remediation && <div className="mt-1"><Remediation r={g.remediation} /></div>}
              </td>
              <td className={`py-2 text-end font-semibold ${g.below ? "text-rose-700" : "text-emerald-700"}`}>{note(g.score, c.max ?? 20)}</td>
              {c.class_average && <td className="py-2 text-end text-slate-600">{g.class_average != null ? fmtNumber(g.class_average) : "—"}</td>}
            </tr>
          ))}
        </tbody>
      </table>
      {compact && <Link to={`/famille/enfants/${id}`} className="mt-3 inline-block text-sm text-brand-700 hover:underline">{t("family.seeAll")}</Link>}
      {!compact && c.pass_mark != null && <p className="mt-3 text-xs text-slate-500">{t("family.passMarkHint", { mark: note(c.pass_mark, c.max ?? 20) })}</p>}
    </div>
  );
}

export function ChildPage() {
  const { childId = "" } = useParams();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["parent", "child", childId], queryFn: () => api<ChildOverview>(`/api/parent/children/${childId}`) });
  if (q.isLoading) return <Loading />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  const c = q.data;
  return (
    <div className="space-y-6">
      <div>
        <Link to="/famille" className="text-sm text-brand-700 hover:underline">← {t("family.title")}</Link>
        <h1 className="mt-1 text-2xl font-semibold text-slate-900">{c.display_name}</h1>
        <p className="text-sm text-slate-500">{[c.groups, c.institution].filter(Boolean).join(" · ")}</p>
      </div>
      <Card title={t("family.grades")}>
        {c.consent ? <ChildGrades id={childId} /> : <Consent child={c} onDone={() => void qc.invalidateQueries({ queryKey: ["parent"] })} />}
      </Card>
    </div>
  );
}

export function NotificationList({ limit }: { limit?: number }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const q = useNotifications();
  const read = useMutation({ mutationFn: (id: string) => api(`/api/notifications/${id}/read`, { method: "POST" }), onSuccess: () => qc.invalidateQueries({ queryKey: notificationsKey }) });
  const all = useMutation({ mutationFn: () => api("/api/notifications/read-all", { method: "POST" }), onSuccess: () => qc.invalidateQueries({ queryKey: notificationsKey }) });
  if (q.isLoading) return <Loading />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  const items = limit ? q.data.items.slice(0, limit) : q.data.items;
  return (
    <Card
      title={t("notif.title")}
      actions={
        <div className="flex items-center gap-3 text-sm">
          {q.data.unread > 0 && <button type="button" className="text-brand-700 hover:underline" onClick={() => all.mutate()}>{t("notif.readAll")}</button>}
          {limit && <Link to="/notifications" className="text-brand-700 hover:underline">{t("notif.seeAll")}</Link>}
        </div>
      }
    >
      {items.length === 0 ? (
        <p className="text-sm text-slate-500">{t("notif.none")}</p>
      ) : (
        <ul className="divide-y divide-slate-100">
          {items.map((n) => (
            <li key={n.id}>
              <button
                type="button"
                className={`block w-full py-2 text-start ${n.read ? "text-slate-600" : "text-slate-900"}`}
                onClick={() => { if (!n.read) read.mutate(n.id); if (n.link) nav(n.link); }}
              >
                <div className="flex items-baseline justify-between gap-3">
                  <span className={`text-sm ${n.read ? "" : "font-semibold"}`}>{!n.read && <span className="me-1 inline-block h-2 w-2 rounded-full bg-brand-600" />}{n.title}</span>
                  <span className="whitespace-nowrap text-xs text-slate-400">{fmtDate(n.at)}</span>
                </div>
                <p className="text-sm">{n.body}</p>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

const PREF_KINDS = ["grade.published", "remediation.done"] as const;

export function NotificationsPage() {
  const qc = useQueryClient();
  const n = useNotifications();
  const prefs = useQuery({ queryKey: ["notifications", "prefs"], queryFn: () => api<{ email: Record<string, boolean> }>("/api/notifications/prefs") });
  const save = useMutation({
    mutationFn: (b: { kind: string; email: boolean }) => api("/api/notifications/prefs", { method: "PUT", body: JSON.stringify(b) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications", "prefs"] }),
  });
  return (
    <div className="space-y-6">
      <NotificationList />
      <Card title={t("notif.prefs")}>
        {!n.data?.email && <p className="mb-2 text-sm text-slate-500">{t("notif.noEmail")}</p>}
        {prefs.data && (
          <div className="space-y-2 text-sm">
            {PREF_KINDS.map((k) => (
              <label key={k} className="flex items-center gap-2">
                <input type="checkbox" checked={prefs.data.email[k] ?? true} disabled={!n.data?.email || save.isPending} onChange={(e) => save.mutate({ kind: k, email: e.target.checked })} />
                {t(`notif.pref.${k}`)}
              </label>
            ))}
          </div>
        )}
        <p className="mt-3 text-xs text-slate-500">{t("notif.quietHint")}</p>
        {save.error && <ErrorBox error={save.error} />}
      </Card>
    </div>
  );
}

export function AccountPage() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const m = useMutation({
    mutationFn: () => api("/api/auth/me/password", { method: "POST", body: JSON.stringify({ current, new: next }) }),
    onSuccess: () => { setCurrent(""); setNext(""); setAgain(""); },
  });
  const input = "w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm";
  return (
    <div className="max-w-md">
      <Card title={t("account.password")}>
        <form className="space-y-3" onSubmit={(e: FormEvent) => { e.preventDefault(); m.mutate(); }}>
          <label className="block text-sm">{t("account.current")}<input type="password" className={input} value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" /></label>
          <label className="block text-sm">{t("account.new")}<input type="password" className={input} value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" /></label>
          <label className="block text-sm">{t("account.again")}<input type="password" className={input} value={again} onChange={(e) => setAgain(e.target.value)} autoComplete="new-password" /></label>
          {next && again && next !== again && <p className="text-xs text-rose-700">{t("account.mismatch")}</p>}
          <p className="text-xs text-slate-500">{t("account.rule")}</p>
          <button className="rounded-md bg-brand-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50" disabled={!current || next.length < 8 || next !== again || m.isPending}>{t("common.save")}</button>
          {m.isSuccess && <p className="text-sm text-emerald-700">{t("account.saved")}</p>}
          {m.error && <ErrorBox error={m.error} />}
        </form>
      </Card>
    </div>
  );
}
