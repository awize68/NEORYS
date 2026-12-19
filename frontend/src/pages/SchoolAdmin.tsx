import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import QRCode from "qrcode";
import { Fragment, useEffect, useState, type FormEvent } from "react";
import { Card, ErrorBox, Loading, Pill } from "../components/ui";
import { api } from "../lib/api";
import { t } from "../i18n";

/* Module Administration (lot S1) : le responsable monte son établissement sans ENT. */

interface Overview {
  institution: { id: string; name: string; country: string; type: string };
  years: { id: string; code: string; label: string; status: string }[];
  groups: { id: string; label: string; level: string | null; school_year_id: string | null; students: number }[];
  subjects: { code: string; label: string }[];
  levels: { code: string; label: string; subjects: string[] }[];
  users: { id: string; display_name: string; username: string; role: string; groups: string[]; guardians?: number; email?: string | null; phone?: string | null }[];
  courses: { id: string; code: string; label: string; discipline: string; group_id: string | null; teacher_ids: string[] }[];
  settings: Record<string, { value: unknown; source: string; locked: boolean }>;
}
interface Credential { user_id: string; display_name: string; username: string; code: string; role: string; group: string | null }
interface Preview { headers: string[]; fields: string[]; mapping: Record<string, number>; rows: string[][]; total: number; to_create: number; to_update: number; errors: string[]; guardians: number }
interface ImportResult { created: Credential[]; updated: number; groups_created: string[]; errors: string[]; guardians: number }
interface Guardian { id: string; parent_id: string; display_name: string; email: string | null; phone: string | null; relation: string; legal: boolean; receives_grades: boolean; consent: boolean }
const RELATIONS = ["mother", "father", "guardian", "other"] as const;

const roleLabel = (r: string) => t(`admin.role.${r === "school_admin" ? "admin" : r}`);
const FIELDS = ["last_name", "first_name", "full_name", "group", "level", "role", "external_id", "email",
  "parent1_name", "parent1_email", "parent1_phone", "parent2_name", "parent2_email", "parent2_phone"];
const fieldLabel = (f: string) => (FIELDS.includes(f) ? t(`admin.field.${f}`) : f);
const btn = "rounded-md bg-brand-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50";
const btn2 = "rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50 disabled:opacity-50";
const input = "rounded-md border border-slate-300 px-2 py-1.5 text-sm";
const post = <T,>(path: string, body: unknown, method = "POST") => api<T>(path, { method, body: JSON.stringify(body) });

export default function SchoolAdmin() {
  const qc = useQueryClient();
  const ov = useQuery({ queryKey: ["school"], queryFn: () => api<Overview>("/api/administration") });
  const [cards, setCards] = useState<Credential[]>([]);
  const refresh = () => qc.invalidateQueries({ queryKey: ["school"] });
  const addCards = (c: Credential[]) => setCards((old) => [...old.filter((o) => !c.some((n) => n.user_id === o.user_id)), ...c]);

  if (ov.isLoading) return <Loading />;
  if (ov.error || !ov.data) return <ErrorBox error={ov.error} />;
  const d = ov.data;
  const year = d.years.find((y) => y.status === "active");
  return (
    <div className="space-y-6">
      <div className="print:hidden">
        <SchoolName name={d.institution.name} onDone={refresh} />
        <p className="text-sm text-slate-500">
          {t("admin.summary", { country: d.institution.country, year: year ? year.label : t("admin.noActiveYear"), groups: d.groups.length, students: d.users.filter((u) => u.role === "student").length, teachers: d.users.filter((u) => u.role === "teacher").length })}
        </p>
      </div>
      <div className="grid gap-6 lg:grid-cols-2 print:hidden">
        <Years d={d} onDone={refresh} />
        <Subjects d={d} onDone={refresh} />
        <Levels d={d} onDone={refresh} />
        <Groups d={d} onDone={refresh} />
        <FamilySettings d={d} onDone={refresh} />
      </div>
      <div className="print:hidden">
        <Courses d={d} onDone={refresh} />
      </div>
      <div className="print:hidden">
        <People d={d} onDone={refresh} onCards={addCards} />
      </div>
      <div className="print:hidden">
        <Import onDone={(c) => { refresh(); addCards(c); }} />
      </div>
      <Cards cards={cards} onClear={() => setCards([])} />
    </div>
  );
}

function SchoolName({ name, onDone }: { name: string; onDone: () => void }) {
  const [edit, setEdit] = useState(false);
  const [value, setValue] = useState(name);
  const m = useMutation({ mutationFn: () => post("/api/administration/institution", { name: value }, "PATCH"), onSuccess: () => { setEdit(false); onDone(); window.location.reload(); } });
  if (!edit)
    return (
      <div className="flex items-center gap-3">
        <h1 className="text-2xl font-semibold text-slate-900">{name}</h1>
        <button type="button" className="text-sm text-brand-700 hover:underline" onClick={() => { setValue(name); setEdit(true); }}>{t("admin.editName")}</button>
      </div>
    );
  return (
    <form className="flex flex-wrap items-center gap-2" onSubmit={(e: FormEvent) => { e.preventDefault(); m.mutate(); }}>
      <input className={`${input} w-96 text-lg`} value={value} onChange={(e) => setValue(e.target.value)} aria-label={t("admin.schoolName")} />
      <button className={btn} disabled={value.trim().length < 2 || m.isPending}>{t("common.save")}</button>
      <button type="button" className={btn2} onClick={() => setEdit(false)}>{t("common.cancel")}</button>
      {m.error && <ErrorBox error={m.error} />}
    </form>
  );
}

function Years({ d, onDone }: { d: Overview; onDone: () => void }) {
  const [code, setCode] = useState("");
  const m = useMutation({ mutationFn: () => post("/api/administration/years", { code, label: t("admin.yearLabel", { code }), activate: true }), onSuccess: () => { setCode(""); onDone(); } });
  return (
    <Card title={t("admin.years")}>
      <ul className="mb-3 space-y-1 text-sm">
        {d.years.map((y) => <li key={y.id}>{y.label} <span className="text-xs text-slate-500">({t(`admin.year.${y.status === "active" || y.status === "planned" ? y.status : "archived"}`)})</span></li>)}
      </ul>
      <form className="flex gap-2" onSubmit={(e: FormEvent) => { e.preventDefault(); m.mutate(); }}>
        <input className={input} placeholder={t("admin.yearExample")} value={code} onChange={(e) => setCode(e.target.value)} />
        <button className={btn} disabled={!code || m.isPending}>{t("admin.openYear")}</button>
      </form>
      <p className="mt-1 text-xs text-slate-500">{t("admin.openYearHint")}</p>
      {m.error && <ErrorBox error={m.error} />}
    </Card>
  );
}

function Subjects({ d, onDone }: { d: Overview; onDone: () => void }) {
  const [label, setLabel] = useState("");
  const src = d.settings["subjects.catalog"];
  const m = useMutation({ mutationFn: (catalog: { code: string; label: string }[]) => post("/api/administration/subjects", { catalog }, "PUT"), onSuccess: () => { setLabel(""); onDone(); } });
  const slug = (s: string) => s.normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  return (
    <Card title={t("admin.subjects")}>
      <div className="mb-3 flex flex-wrap gap-2">
        {d.subjects.map((s) => (
          <span key={s.code} className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-sm">
            {s.label}
            {!src?.locked && <button type="button" aria-label={t("admin.removeItem", { label: s.label })} className="text-slate-400 hover:text-red-600" onClick={() => m.mutate(d.subjects.filter((x) => x.code !== s.code))}>×</button>}
          </span>
        ))}
      </div>
      {src?.locked ? (
        <p className="text-xs text-slate-500">{t("admin.catalogLocked")}</p>
      ) : (
        <form className="flex gap-2" onSubmit={(e: FormEvent) => { e.preventDefault(); m.mutate([...d.subjects, { code: slug(label), label }]); }}>
          <input className={input} placeholder={t("admin.newSubject")} value={label} onChange={(e) => setLabel(e.target.value)} />
          <button className={btn} disabled={!label.trim() || m.isPending}>{t("common.add")}</button>
        </form>
      )}
      {m.error && <ErrorBox error={m.error} />}
    </Card>
  );
}

function LevelSelect({ d, value, onChange }: { d: Overview; value: string; onChange: (v: string) => void }) {
  return (
    <select className={input} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{t("admin.levelPlaceholder")}</option>
      {d.levels.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
    </select>
  );
}

function Groups({ d, onDone }: { d: Overview; onDone: () => void }) {
  const [label, setLabel] = useState("");
  const [level, setLevel] = useState("");
  const m = useMutation({ mutationFn: () => post("/api/administration/groups", { label, level: level || null }), onSuccess: () => { setLabel(""); setLevel(""); onDone(); } });
  const setGroupLevel = useMutation({ mutationFn: ({ id, lv }: { id: string; lv: string }) => post(`/api/administration/groups/${id}/level`, { level: lv || null }, "PUT"), onSuccess: onDone });
  return (
    <Card title={t("admin.classes")}>
      <table className="mb-3 w-full text-sm">
        <tbody>
          {d.groups.map((g) => (
            <tr key={g.id} className="border-t border-slate-100">
              <td className="py-1">{g.label}</td>
              <td className="py-1"><LevelSelect d={d} value={g.level ?? ""} onChange={(lv) => setGroupLevel.mutate({ id: g.id, lv })} /></td>
              <td className="py-1 text-end text-slate-500">{t("admin.students", { count: g.students })}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <form className="flex flex-wrap gap-2" onSubmit={(e: FormEvent) => { e.preventDefault(); m.mutate(); }}>
        <input className={input} placeholder={t("admin.newClass")} value={label} onChange={(e) => setLabel(e.target.value)} />
        <LevelSelect d={d} value={level} onChange={setLevel} />
        <button className={btn} disabled={!label.trim() || m.isPending}>{t("admin.createClass")}</button>
      </form>
      <p className="mt-1 text-xs text-slate-500">{t("admin.classLevelHint")}</p>
      {(m.error || setGroupLevel.error) && <ErrorBox error={m.error ?? setGroupLevel.error} />}
    </Card>
  );
}

function Levels({ d, onDone }: { d: Overview; onDone: () => void }) {
  const [draft, setDraft] = useState(d.levels);
  const [label, setLabel] = useState("");
  useEffect(() => setDraft(d.levels), [d.levels]);
  const save = useMutation({ mutationFn: (catalog: Overview["levels"]) => post("/api/administration/levels", { catalog }, "PUT"), onSuccess: onDone });
  const toggle = (code: string, subj: string) =>
    setDraft(draft.map((l) => (l.code !== code ? l : { ...l, subjects: l.subjects.includes(subj) ? l.subjects.filter((x) => x !== subj) : [...l.subjects, subj] })));
  return (
    <Card title={t("admin.levels")}>
      <div className="space-y-3">
        {draft.map((l) => (
          <div key={l.code} className="rounded-md border border-slate-200 p-2">
            <div className="mb-1 text-sm font-medium">{l.label}</div>
            <div className="flex flex-wrap gap-3 text-sm">
              {d.subjects.map((s) => (
                <label key={s.code} className="inline-flex items-center gap-1">
                  <input type="checkbox" checked={l.subjects.includes(s.code)} onChange={() => toggle(l.code, s.code)} />
                  {s.label}
                </label>
              ))}
            </div>
          </div>
        ))}
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <input className={input} placeholder={t("admin.newLevel")} value={label} onChange={(e) => setLabel(e.target.value)} />
        <button type="button" className={btn2} disabled={!label.trim()} onClick={() => { setDraft([...draft, { code: label.trim(), label: label.trim(), subjects: [] }]); setLabel(""); }}>{t("admin.addLevel")}</button>
        <button type="button" className={btn} disabled={save.isPending} onClick={() => save.mutate(draft)}>{t("common.save")}</button>
      </div>
      <p className="mt-1 text-xs text-slate-500">{t("admin.levelsHint")}</p>
      {save.error && <ErrorBox error={save.error} />}
    </Card>
  );
}

function Courses({ d, onDone }: { d: Overview; onDone: () => void }) {
  const teachers = d.users.filter((u) => u.role === "teacher");
  const name = (id: string) => d.users.find((u) => u.id === id)?.display_name ?? "?";
  const [group, setGroup] = useState("");
  const [subject, setSubject] = useState("");
  const [tids, setTids] = useState<string[]>([]);
  const m = useMutation({ mutationFn: () => post("/api/administration/courses", { group_id: group, discipline: subject, teacher_ids: tids }), onSuccess: () => { setTids([]); onDone(); } });
  const assign = useMutation({ mutationFn: ({ id, t }: { id: string; t: string }) => post(`/api/administration/courses/${id}/teachers`, { teacher_ids: t ? [t] : [] }, "PUT"), onSuccess: onDone });
  return (
    <Card title={t("admin.folders")}>
      <p className="mb-3 text-xs text-slate-500">{t("admin.foldersHint")}</p>
      <div className="mb-4 grid gap-3 md:grid-cols-2 lg:grid-cols-3">
        {d.groups.map((g) => {
          const folders = d.courses.filter((c) => c.group_id === g.id);
          if (folders.length === 0) return null;
          return (
            <div key={g.id} className="rounded-md border border-slate-200 p-2">
              <div className="mb-1 text-sm font-medium">{g.label}</div>
              {folders.map((c) => (
                <div key={c.id} className="flex items-center justify-between gap-2 py-0.5 text-sm">
                  <span>📁 {d.subjects.find((s) => s.code === c.discipline)?.label ?? c.discipline}</span>
                  <select className={`${input} py-0.5`} value={c.teacher_ids[0] ?? ""} onChange={(e) => assign.mutate({ id: c.id, t: e.target.value })} title={c.teacher_ids.map(name).join(", ")}>
                    <option value="">{t("admin.noTeacher")}</option>
                    {teachers.map((t) => <option key={t.id} value={t.id}>{t.display_name}</option>)}
                  </select>
                </div>
              ))}
            </div>
          );
        })}
      </div>
      <p className="mb-2 text-sm font-medium text-slate-700">{t("admin.addFolder")}</p>
      <form className="space-y-2" onSubmit={(e: FormEvent) => { e.preventDefault(); m.mutate(); }}>
        <div className="flex flex-wrap gap-2">
          <select className={input} value={group} onChange={(e) => setGroup(e.target.value)}>
            <option value="">{t("admin.classPlaceholder")}</option>
            {d.groups.map((g) => <option key={g.id} value={g.id}>{g.label}</option>)}
          </select>
          <select className={input} value={subject} onChange={(e) => setSubject(e.target.value)}>
            <option value="">{t("admin.subjectPlaceholder")}</option>
            {d.subjects.map((s) => <option key={s.code} value={s.code}>{s.label}</option>)}
          </select>
        </div>
        <div className="flex flex-wrap gap-3 text-sm">
          {teachers.map((t) => (
            <label key={t.id} className="inline-flex items-center gap-1">
              <input type="checkbox" checked={tids.includes(t.id)} onChange={(e) => setTids(e.target.checked ? [...tids, t.id] : tids.filter((x) => x !== t.id))} />
              {t.display_name}
            </label>
          ))}
        </div>
        <button className={btn} disabled={!group || !subject || m.isPending}>{t("admin.createFolder")}</button>
      </form>
      {(m.error || assign.error) && <ErrorBox error={m.error ?? assign.error} />}
    </Card>
  );
}

function People({ d, onDone, onCards }: { d: Overview; onDone: () => void; onCards: (c: Credential[]) => void }) {
  const [role, setRole] = useState("student");
  const [name, setName] = useState("");
  const [group, setGroup] = useState("");
  const [filter, setFilter] = useState("student");
  const [open, setOpen] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: () => post<Credential>("/api/administration/users", { display_name: name, role, group_id: role === "student" && group ? group : null }),
    onSuccess: (c) => { setName(""); onCards([c]); onDone(); },
  });
  const reset = useMutation({ mutationFn: (id: string) => post<Credential>(`/api/administration/users/${id}/reset-code`, {}), onSuccess: (c) => onCards([c]) });
  const groupLabel = (id: string) => d.groups.find((g) => g.id === id)?.label ?? "";
  const list = d.users.filter((u) => (filter === "admin" ? u.role === "admin" : u.role === filter));
  return (
    <Card title={t("admin.people")}>
      <form className="mb-4 flex flex-wrap gap-2" onSubmit={(e: FormEvent) => { e.preventDefault(); create.mutate(); }}>
        <select className={input} value={role} onChange={(e) => setRole(e.target.value)}>
          <option value="student">{t("admin.role.student")}</option>
          <option value="teacher">{t("admin.role.teacher")}</option>
          <option value="school_admin">{t("admin.role.admin")}</option>
        </select>
        <input className={input} placeholder={t("admin.namePlaceholder")} value={name} onChange={(e) => setName(e.target.value)} />
        {role === "student" && (
          <select className={input} value={group} onChange={(e) => setGroup(e.target.value)}>
            <option value="">{t("admin.classPlaceholder")}</option>
            {d.groups.map((g) => <option key={g.id} value={g.id}>{g.label}</option>)}
          </select>
        )}
        <button className={btn} disabled={!name.trim() || create.isPending}>{t("admin.createAccount")}</button>
      </form>
      {create.error && <ErrorBox error={create.error} />}
      <div className="mb-2 flex gap-2 text-sm">
        {(["student", "teacher", "admin", "parent"] as const).map((r) => (
          <button key={r} type="button" onClick={() => setFilter(r)} className={`rounded-full px-3 py-0.5 ${filter === r ? "bg-brand-50 text-brand-700 ring-1 ring-brand-200" : "text-slate-600 hover:bg-slate-50"}`}>
            {t(`admin.roles.${r}`)} ({d.users.filter((u) => u.role === r).length})
          </button>
        ))}
      </div>
      <table className="w-full text-sm">
        <tbody>
          {list.map((u) => (
            <Fragment key={u.id}>
              <tr className="border-t border-slate-100">
                <td className="py-1">{u.display_name}</td>
                <td className="py-1 font-mono text-xs text-slate-500">{u.username}</td>
                <td className="py-1 text-slate-500">{u.role === "parent" ? u.phone : u.groups.map(groupLabel).join(", ")}</td>
                <td className="py-1 text-end whitespace-nowrap">
                  {u.role === "student" && (
                    <button type="button" className="me-3 text-xs text-brand-700 hover:underline" onClick={() => setOpen(open === u.id ? null : u.id)}>
                      {t("admin.guardians.button", { count: u.guardians ?? 0 })}
                    </button>
                  )}
                  <button type="button" className="text-xs text-brand-700 hover:underline" onClick={() => reset.mutate(u.id)}>{t("admin.newCode")}</button>
                </td>
              </tr>
              {open === u.id && (
                <tr><td colSpan={4} className="bg-slate-50 p-3"><Guardians studentId={u.id} onCards={onCards} onDone={onDone} /></td></tr>
              )}
            </Fragment>
          ))}
        </tbody>
      </table>
      {reset.error && <ErrorBox error={reset.error} />}
    </Card>
  );
}

function Guardians({ studentId, onCards, onDone }: { studentId: string; onCards: (c: Credential[]) => void; onDone: () => void }) {
  const qc = useQueryClient();
  const key = ["school", "guardians", studentId];
  const q = useQuery({ queryKey: key, queryFn: () => api<{ guardians: Guardian[] }>(`/api/administration/students/${studentId}/guardians`) });
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [relation, setRelation] = useState<string>("mother");
  const [emailed, setEmailed] = useState<boolean | null>(null);
  const refresh = () => { void qc.invalidateQueries({ queryKey: key }); onDone(); };
  const add = useMutation({
    mutationFn: () => post<{ guardians: Guardian[]; credential: Credential | null; emailed: boolean }>(`/api/administration/students/${studentId}/guardians`, { display_name: name, email, phone, relation }),
    onSuccess: (r) => { setName(""); setEmail(""); setPhone(""); setEmailed(r.credential ? r.emailed : null); if (r.credential) onCards([r.credential]); refresh(); },
  });
  const remove = useMutation({ mutationFn: (id: string) => api(`/api/administration/guardians/${id}`, { method: "DELETE" }), onSuccess: refresh });
  return (
    <div className="space-y-3 text-sm">
      {q.data && q.data.guardians.length === 0 && <p className="text-slate-500">{t("admin.guardians.none")}</p>}
      {q.data?.guardians.map((g) => (
        <div key={g.id} className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <span className="font-medium">{g.display_name}</span>
          <span className="text-slate-500">{t(`admin.relation.${g.relation}`)}</span>
          <span className="font-mono text-xs" dir="ltr">{g.email}</span>
          <span className="font-mono text-xs" dir="ltr">{g.phone}</span>
          <Pill cls={g.consent ? "bg-emerald-50 text-emerald-800 ring-emerald-200" : "bg-amber-50 text-amber-800 ring-amber-200"}>{t(g.consent ? "admin.guardians.consent" : "admin.guardians.noConsent")}</Pill>
          <button type="button" className="text-xs text-rose-700 hover:underline" onClick={() => remove.mutate(g.id)}>{t("admin.guardians.remove")}</button>
        </div>
      ))}
      <form className="flex flex-wrap gap-2" onSubmit={(e: FormEvent) => { e.preventDefault(); add.mutate(); }}>
        <input className={input} placeholder={t("admin.guardians.name")} value={name} onChange={(e) => setName(e.target.value)} />
        <select className={input} value={relation} onChange={(e) => setRelation(e.target.value)}>
          {RELATIONS.map((r) => <option key={r} value={r}>{t(`admin.relation.${r}`)}</option>)}
        </select>
        <input className={input} type="email" placeholder={t("admin.guardians.email")} value={email} onChange={(e) => setEmail(e.target.value)} dir="ltr" />
        <input className={input} type="tel" placeholder={t("admin.guardians.phone")} value={phone} onChange={(e) => setPhone(e.target.value)} dir="ltr" />
        <button className={btn} disabled={!name.trim() || !email.trim() || !phone.trim() || add.isPending}>{t("admin.guardians.add")}</button>
      </form>
      <p className="text-xs text-slate-500">{t("admin.guardians.hint")}</p>
      {emailed !== null && <p className="text-xs text-emerald-700">{t(emailed ? "admin.guardians.emailed" : "admin.guardians.cardOnly")}</p>}
      {(add.error || remove.error) && <ErrorBox error={add.error ?? remove.error} />}
    </div>
  );
}

function Import({ onDone }: { onDone: (c: Credential[]) => void }) {
  const [content, setContent] = useState("");
  const [mapping, setMapping] = useState<Record<string, number> | null>(null);
  const [defaultRole, setDefaultRole] = useState("student");
  const preview = useMutation({ mutationFn: (m: Record<string, number> | null) => post<Preview>("/api/administration/import/preview", { content, mapping: m, default_role: defaultRole }), onSuccess: (p) => setMapping(p.mapping) });
  const commit = useMutation({ mutationFn: () => post<ImportResult>("/api/administration/import", { content, mapping, default_role: defaultRole }), onSuccess: (r) => onDone(r.created) });
  const p = preview.data;
  const onFile = async (f: File | undefined) => {
    if (!f) return;
    setContent(await f.text());
    setMapping(null);
    preview.reset();
    commit.reset();
  };
  const remap = (field: string, col: string) => {
    const next = { ...(mapping ?? {}) };
    if (col === "") delete next[field];
    else next[field] = Number(col);
    setMapping(next);
    preview.mutate(next);
  };
  return (
    <Card title={t("admin.import")}>
      <p className="mb-2 text-sm text-slate-600">{t("admin.importHint")}</p>
      <div className="flex flex-wrap items-center gap-2">
        <input type="file" accept=".csv,text/csv,text/plain" onChange={(e) => void onFile(e.target.files?.[0])} className="text-sm" />
        <select className={input} value={defaultRole} onChange={(e) => setDefaultRole(e.target.value)}>
          <option value="student">{t("admin.defaultStudents")}</option>
          <option value="teacher">{t("admin.defaultTeachers")}</option>
        </select>
        <button type="button" className={btn2} disabled={!content || preview.isPending} onClick={() => preview.mutate(mapping)}>{t("admin.preview")}</button>
      </div>
      {preview.error && <ErrorBox error={preview.error} />}
      {p && (
        <div className="mt-4 space-y-3">
          <div className="flex flex-wrap gap-3 text-sm">
            {p.fields.map((f) => (
              <label key={f} className="flex items-center gap-1">
                <span className="text-slate-600">{fieldLabel(f)}</span>
                <select className={input} value={mapping?.[f] ?? ""} onChange={(e) => remap(f, e.target.value)}>
                  <option value="">—</option>
                  {p.headers.map((h, i) => <option key={i} value={i}>{h}</option>)}
                </select>
              </label>
            ))}
          </div>
          <table className="w-full text-xs">
            <thead><tr>{p.headers.map((h, i) => <th key={i} className="text-start text-slate-500">{h}</th>)}</tr></thead>
            <tbody>{p.rows.map((r, i) => <tr key={i} className="border-t border-slate-100">{r.map((c, j) => <td key={j} className="py-0.5 pe-2">{c}</td>)}</tr>)}</tbody>
          </table>
          <p className="text-sm">{t("admin.previewSummary", { total: p.total, create: p.to_create, update: p.to_update })}{p.guardians > 0 && t("admin.previewGuardians", { count: p.guardians })}</p>
          {p.errors.length > 0 && <ul className="text-xs text-amber-700">{p.errors.map((e) => <li key={e}>{e}</li>)}</ul>}
          <button type="button" className={btn} disabled={commit.isPending || commit.isSuccess} onClick={() => commit.mutate()}>{t("admin.doImport")}</button>
          {commit.error && <ErrorBox error={commit.error} />}
          {commit.data && (
            <p className="text-sm text-emerald-700">
              {t("admin.importDone", { created: commit.data.created.length, updated: commit.data.updated })}
              {commit.data.groups_created.length > 0 && t("admin.groupsCreated", { groups: commit.data.groups_created.join(", ") })}{t("admin.cardsReady")}
            </p>
          )}
        </div>
      )}
    </Card>
  );
}

function QR({ text }: { text: string }) {
  const [src, setSrc] = useState("");
  useEffect(() => { void QRCode.toDataURL(text, { margin: 0, width: 96 }).then(setSrc); }, [text]);
  return src ? <img src={src} alt="" className="h-20 w-20" /> : <div className="h-20 w-20" />;
}

function Cards({ cards, onClear }: { cards: Credential[]; onClear: () => void }) {
  if (cards.length === 0) return null;
  const origin = window.location.origin;
  return (
    <Card title={t("admin.cards", { count: cards.length })}>
      <div className="mb-3 flex gap-2 print:hidden">
        <button type="button" className={btn} onClick={() => window.print()}>{t("admin.printCards")}</button>
        <button type="button" className={btn2} onClick={onClear}>{t("admin.clear")}</button>
        <p className="self-center text-xs text-slate-500">{t("admin.cardsOnce")}</p>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 print:grid-cols-2">
        {cards.map((c) => (
          <div key={c.user_id} className="flex break-inside-avoid items-center gap-3 rounded-lg border border-dashed border-slate-400 p-3">
            <QR text={`${origin}/connexion?u=${encodeURIComponent(c.username)}`} />
            <div className="text-sm">
              <div className="font-semibold">{c.display_name}</div>
              <div className="text-xs text-slate-500">{roleLabel(c.role)}{c.group ? ` · ${c.group}` : ""}</div>
              <div className="mt-1">{t("admin.cardUsername")}<span className="font-mono">{c.username}</span></div>
              <div>{t("admin.cardCode")}<span className="font-mono text-base font-bold tracking-widest">{c.code}</span></div>
              <div className="text-xs text-slate-500">{origin.replace(/^https?:\/\//, "")}</div>
            </div>
          </div>
        ))}
      </div>
    </Card>
  );
}

/** Ce que voient les familles : moyenne de la classe (désactivée par défaut). */
function FamilySettings({ d, onDone }: { d: Overview; onDone: () => void }) {
  const m = useMutation({ mutationFn: ({ key, value }: { key: string; value: boolean }) => post(`/api/administration/settings/${key}`, { value }, "PUT"), onSuccess: onDone });
  const rows: [string, string, string][] = [
    ["grades.class_average", "admin.classAverage", "admin.classAverageHint"],
    ["attendance.notify_parents", "admin.attNotify", "admin.attNotifyHint"],
    ["attendance.sms", "admin.attSms", "admin.attSmsHint"],
  ];
  return (
    <Card title={t("admin.familySettings")}>
      <div className="space-y-3">
        {rows.map(([key, label, hint]) => {
          const cur = d.settings[key];
          return (
            <label key={key} className="flex items-start gap-2 text-sm text-slate-700">
              <input type="checkbox" className="mt-1" checked={!!cur?.value} disabled={m.isPending || cur?.locked} onChange={(e) => m.mutate({ key, value: e.target.checked })} />
              <span>
                {t(label)}
                <span className="block text-xs text-slate-500">{t(hint)}</span>
              </span>
            </label>
          );
        })}
      </div>
      {m.error && <ErrorBox error={m.error} />}
    </Card>
  );
}
