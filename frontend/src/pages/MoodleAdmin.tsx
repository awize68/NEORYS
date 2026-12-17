import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Card, ErrorBox, Loading, Pill } from "../components/ui";
import { fmtDate, t } from "../i18n";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";

/** Écran du Responsable : brancher Moodle une fois pour tout l'établissement (LTI 1.3 et services web). */
type Platform = {
  id: string; name: string; issuer: string; client_id: string; deployment_ids: string[]; tool_url: string;
  auth_login_url: string; jwks_url: string; ws_url: string; has_ws_token: boolean; send_messages: boolean; active: boolean;
  last_sync_at: string | null; last_sync_report: { courses: number; grades: number; new: number; messages: number; errors: string[] } | null;
  courses: { context: string; course: { code: string; label: string } }[];
  demo: boolean; demo_users: string[]; tool: { login: string; launch: string; jwks: string };
};
type Form = { name: string; issuer: string; client_id: string; deployment_ids: string; tool_url: string; ws_token: string; send_messages: boolean };

const empty = (): Form => ({ name: "Moodle", issuer: "", client_id: "", deployment_ids: "", tool_url: window.location.origin, ws_token: "", send_messages: true });

function Copy({ label, value }: { label: string; value: string }) {
  const [done, setDone] = useState(false);
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span className="w-56 shrink-0 text-slate-600">{label}</span>
      <code className="min-w-0 flex-1 truncate rounded bg-slate-100 px-2 py-1 text-xs">{value}</code>
      <button type="button" className="text-xs text-brand-700 hover:underline"
        onClick={() => {
          // Pas de presse-papiers hors HTTPS : on sélectionne le texte à la place.
          if (navigator.clipboard) void navigator.clipboard.writeText(value).then(() => setDone(true));
          else window.prompt(label, value);
        }}>
        {done ? t("moodle.copied") : t("moodle.copy")}
      </button>
    </div>
  );
}

function PlatformForm({ initial, onSave, onCancel, busy, error }: { initial: Form; onSave: (f: Form) => void; onCancel?: () => void; busy: boolean; error: unknown }) {
  const [f, setF] = useState(initial);
  const field = (k: keyof Form, label: string, hint?: string, type = "text") => (
    <label className="block text-sm">
      <span className="text-slate-700">{label}</span>
      <input type={type} value={String(f[k])} onChange={(e) => setF({ ...f, [k]: e.target.value })}
        className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm" autoComplete="off" />
      {hint && <span className="text-xs text-slate-500">{hint}</span>}
    </label>
  );
  return (
    <form className="grid gap-3 md:grid-cols-2" onSubmit={(e) => { e.preventDefault(); onSave(f); }}>
      {field("name", t("moodle.f.name"))}
      {field("issuer", t("moodle.f.issuer"), t("moodle.f.issuerHint"))}
      {field("client_id", t("moodle.f.client"), t("moodle.f.clientHint"))}
      {field("deployment_ids", t("moodle.f.deployment"), t("moodle.f.deploymentHint"))}
      {field("tool_url", t("moodle.f.toolUrl"), t("moodle.f.toolUrlHint"))}
      {field("ws_token", t("moodle.f.token"), t("moodle.f.tokenHint"), "password")}
      <label className="flex items-center gap-2 text-sm md:col-span-2">
        <input type="checkbox" checked={f.send_messages} onChange={(e) => setF({ ...f, send_messages: e.target.checked })} />
        {t("moodle.f.messages")}
      </label>
      <div className="flex gap-2 md:col-span-2">
        <button type="submit" disabled={busy} className="rounded-md bg-brand-600 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50">{t("common.save")}</button>
        {onCancel && <button type="button" onClick={onCancel} className="px-3 py-1.5 text-sm text-slate-600">{t("common.cancel")}</button>}
      </div>
      {!!error && <p className="text-sm text-rose-700 md:col-span-2">{(error as Error).message}</p>}
    </form>
  );
}

export default function MoodleAdmin() {
  const qc = useQueryClient();
  const { logout } = useAuth();
  const q = useQuery({ queryKey: ["lti", "platforms"], queryFn: () => api<Platform[]>("/api/lti/platforms") });
  const [editing, setEditing] = useState<string | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["lti", "platforms"] });
  const body = (f: Form) => JSON.stringify({ ...f, deployment_ids: f.deployment_ids.split(",").map((x) => x.trim()).filter(Boolean), ws_token: f.ws_token || null });
  const create = useMutation({ mutationFn: (f: Form) => api("/api/lti/platforms", { method: "POST", body: body(f) }), onSuccess: () => { setEditing(null); void refresh(); } });
  const edit = useMutation({ mutationFn: ({ id, f }: { id: string; f: Form }) => api(`/api/lti/platforms/${id}`, { method: "PATCH", body: body(f) }), onSuccess: () => { setEditing(null); void refresh(); } });
  const sync = useMutation({ mutationFn: (id: string) => api(`/api/lti/platforms/${id}/sync`, { method: "POST" }), onSuccess: () => void refresh() });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const list = q.data ?? [];
  const tryAs = (user: string) => { logout(); window.location.href = `/api/lti/demo/start?user=${encodeURIComponent(user)}`; };
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">{t("moodle.title")}</h1>
        <p className="text-sm text-slate-500">{t("moodle.intro")}</p>
      </div>
      {list.map((p) => (
        <Card key={p.id} title={<span>{p.name} {p.demo && <Pill cls="bg-amber-50 text-amber-800 ring-amber-200">{t("moodle.demo")}</Pill>}</span>}
          actions={<button type="button" className="text-sm text-brand-700 hover:underline" onClick={() => setEditing(editing === p.id ? null : p.id)}>{t("moodle.edit")}</button>}>
          {editing === p.id ? (
            <PlatformForm initial={{ name: p.name, issuer: p.issuer, client_id: p.client_id, deployment_ids: p.deployment_ids.join(", "), tool_url: p.tool_url, ws_token: "", send_messages: p.send_messages }}
              onSave={(f) => edit.mutate({ id: p.id, f })} onCancel={() => setEditing(null)} busy={edit.isPending} error={edit.error} />
          ) : (
            <div className="space-y-4">
              <section className="space-y-1">
                <h3 className="text-sm font-semibold text-slate-800">{t("moodle.toMoodle")}</h3>
                <p className="text-xs text-slate-500">{t("moodle.toMoodleHint")}</p>
                <Copy label={t("moodle.toolUrl")} value={p.tool.launch} />
                <Copy label={t("moodle.loginUrl")} value={p.tool.login} />
                <Copy label={t("moodle.redirect")} value={p.tool.launch} />
                <Copy label={t("moodle.keyset")} value={p.tool.jwks} />
              </section>
              <section className="text-sm">
                <h3 className="font-semibold text-slate-800">{t("moodle.state")}</h3>
                <p className="text-slate-700">{p.issuer} · {t("moodle.client", { id: p.client_id })}</p>
                <p className="text-slate-700">{p.has_ws_token ? t("moodle.tokenOk") : t("moodle.tokenMissing")} · {p.send_messages ? t("moodle.messagesOn") : t("moodle.messagesOff")}</p>
              </section>
              <section className="text-sm">
                <h3 className="font-semibold text-slate-800">{t("moodle.courses")}</h3>
                {p.courses.length === 0 ? <p className="text-slate-500">{t("moodle.noCourse")}</p> : (
                  <ul className="list-inside list-disc text-slate-700">
                    {p.courses.map((c) => <li key={c.context}>{t("moodle.courseLink", { context: c.context, course: c.course.label })}</li>)}
                  </ul>
                )}
              </section>
              <section className="space-y-2 text-sm">
                <div className="flex flex-wrap items-center gap-3">
                  <button type="button" disabled={sync.isPending || !p.has_ws_token} onClick={() => sync.mutate(p.id)}
                    className="rounded-md border border-slate-300 px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50">
                    {sync.isPending ? t("moodle.syncing") : t("moodle.sync")}
                  </button>
                  {p.last_sync_at && p.last_sync_report && (
                    <span className="text-slate-600">
                      {t("moodle.lastSync", { at: fmtDate(p.last_sync_at, { dateStyle: "short", timeStyle: "short" }), grades: p.last_sync_report.grades, messages: p.last_sync_report.messages })}
                    </span>
                  )}
                </div>
                {p.last_sync_report?.errors.map((e) => <p key={e} className="text-rose-700">{e}</p>)}
                {sync.error && <p className="text-rose-700">{(sync.error as Error).message}</p>}
              </section>
              {p.demo && (
                <section className="space-y-2 rounded-md bg-amber-50 p-3 text-sm">
                  <p className="text-amber-950">{t("moodle.demoHint")}</p>
                  <div className="flex flex-wrap gap-2">
                    {p.demo_users.map((u) => (
                      <button key={u} type="button" onClick={() => tryAs(u)} className="rounded-md bg-white px-3 py-1 text-sm font-medium text-amber-900 ring-1 ring-amber-200 hover:bg-amber-100">
                        {t("moodle.tryAs", { user: u })}
                      </button>
                    ))}
                  </div>
                </section>
              )}
            </div>
          )}
        </Card>
      ))}
      {editing === "new" ? (
        <Card title={t("moodle.add")}><PlatformForm initial={empty()} onSave={(f) => create.mutate(f)} onCancel={() => setEditing(null)} busy={create.isPending} error={create.error} /></Card>
      ) : (
        <button type="button" onClick={() => setEditing("new")} className="rounded-md bg-brand-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-700">{t("moodle.add")}</button>
      )}
      <Card title={t("moodle.howto")}>
        <ol className="list-inside list-decimal space-y-1 text-sm text-slate-700">
          <li>{t("moodle.step1")}</li>
          <li>{t("moodle.step2")}</li>
          <li>{t("moodle.step3")}</li>
          <li>{t("moodle.step4")}</li>
        </ol>
      </Card>
    </div>
  );
}
