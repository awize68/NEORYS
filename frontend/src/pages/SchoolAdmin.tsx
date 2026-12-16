import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import QRCode from "qrcode";
import { useEffect, useState, type FormEvent } from "react";
import { Card, ErrorBox, Loading } from "../components/ui";
import { api } from "../lib/api";

/* Module Administration (lot S1) : le responsable monte son établissement sans ENT. */

interface Overview {
  institution: { id: string; name: string; country: string; type: string };
  years: { id: string; code: string; label: string; status: string }[];
  groups: { id: string; label: string; level: string | null; school_year_id: string | null; students: number }[];
  subjects: { code: string; label: string }[];
  levels: { code: string; label: string; subjects: string[] }[];
  users: { id: string; display_name: string; username: string; role: string; groups: string[] }[];
  courses: { id: string; code: string; label: string; discipline: string; group_id: string | null; teacher_ids: string[] }[];
  settings: Record<string, { value: unknown; source: string; locked: boolean }>;
}
interface Credential { user_id: string; display_name: string; username: string; code: string; role: string; group: string | null }
interface Preview { headers: string[]; fields: string[]; mapping: Record<string, number>; rows: string[][]; total: number; to_create: number; to_update: number; errors: string[] }
interface ImportResult { created: Credential[]; updated: number; groups_created: string[]; errors: string[] }

const ROLE = { student: "Élève", teacher: "Enseignant", admin: "Responsable", school_admin: "Responsable" } as Record<string, string>;
const FIELD = { last_name: "Nom", first_name: "Prénom", full_name: "Nom complet", group: "Classe", level: "Niveau", role: "Rôle", external_id: "Matricule", email: "E-mail" } as Record<string, string>;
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
          {d.institution.country} · {year ? year.label : "aucune année active"} · {d.groups.length} classes · {d.users.filter((u) => u.role === "student").length} élèves · {d.users.filter((u) => u.role === "teacher").length} enseignants
        </p>
      </div>
      <div className="grid gap-6 lg:grid-cols-2 print:hidden">
        <Years d={d} onDone={refresh} />
        <Subjects d={d} onDone={refresh} />
        <Levels d={d} onDone={refresh} />
        <Groups d={d} onDone={refresh} />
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
        <button type="button" className="text-sm text-brand-700 hover:underline" onClick={() => { setValue(name); setEdit(true); }}>Modifier le nom</button>
      </div>
    );
  return (
    <form className="flex flex-wrap items-center gap-2" onSubmit={(e: FormEvent) => { e.preventDefault(); m.mutate(); }}>
      <input className={`${input} w-96 text-lg`} value={value} onChange={(e) => setValue(e.target.value)} aria-label="Nom de l'établissement" />
      <button className={btn} disabled={value.trim().length < 2 || m.isPending}>Enregistrer</button>
      <button type="button" className={btn2} onClick={() => setEdit(false)}>Annuler</button>
      {m.error && <ErrorBox error={m.error} />}
    </form>
  );
}

function Years({ d, onDone }: { d: Overview; onDone: () => void }) {
  const [code, setCode] = useState("");
  const m = useMutation({ mutationFn: () => post("/api/administration/years", { code, label: `Année ${code}`, activate: true }), onSuccess: () => { setCode(""); onDone(); } });
  return (
    <Card title="Années scolaires">
      <ul className="mb-3 space-y-1 text-sm">
        {d.years.map((y) => <li key={y.id}>{y.label} <span className="text-xs text-slate-500">({y.status === "active" ? "active" : y.status === "planned" ? "prévue" : "archivée"})</span></li>)}
      </ul>
      <form className="flex gap-2" onSubmit={(e: FormEvent) => { e.preventDefault(); m.mutate(); }}>
        <input className={input} placeholder="ex. 2027-2028" value={code} onChange={(e) => setCode(e.target.value)} />
        <button className={btn} disabled={!code || m.isPending}>Ouvrir cette année</button>
      </form>
      <p className="mt-1 text-xs text-slate-500">L'année ouverte devient active ; la précédente est archivée.</p>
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
    <Card title="Matières">
      <div className="mb-3 flex flex-wrap gap-2">
        {d.subjects.map((s) => (
          <span key={s.code} className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-sm">
            {s.label}
            {!src?.locked && <button type="button" aria-label={`Retirer ${s.label}`} className="text-slate-400 hover:text-red-600" onClick={() => m.mutate(d.subjects.filter((x) => x.code !== s.code))}>×</button>}
          </span>
        ))}
      </div>
      {src?.locked ? (
        <p className="text-xs text-slate-500">Catalogue imposé par votre réseau.</p>
      ) : (
        <form className="flex gap-2" onSubmit={(e: FormEvent) => { e.preventDefault(); m.mutate([...d.subjects, { code: slug(label), label }]); }}>
          <input className={input} placeholder="Nouvelle matière" value={label} onChange={(e) => setLabel(e.target.value)} />
          <button className={btn} disabled={!label.trim() || m.isPending}>Ajouter</button>
        </form>
      )}
      {m.error && <ErrorBox error={m.error} />}
    </Card>
  );
}

function LevelSelect({ d, value, onChange }: { d: Overview; value: string; onChange: (v: string) => void }) {
  return (
    <select className={input} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">Niveau…</option>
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
    <Card title="Classes">
      <table className="mb-3 w-full text-sm">
        <tbody>
          {d.groups.map((g) => (
            <tr key={g.id} className="border-t border-slate-100">
              <td className="py-1">{g.label}</td>
              <td className="py-1"><LevelSelect d={d} value={g.level ?? ""} onChange={(lv) => setGroupLevel.mutate({ id: g.id, lv })} /></td>
              <td className="py-1 text-right text-slate-500">{g.students} élève{g.students > 1 ? "s" : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <form className="flex flex-wrap gap-2" onSubmit={(e: FormEvent) => { e.preventDefault(); m.mutate(); }}>
        <input className={input} placeholder="Nom (ex. 6e B)" value={label} onChange={(e) => setLabel(e.target.value)} />
        <LevelSelect d={d} value={level} onChange={setLevel} />
        <button className={btn} disabled={!label.trim() || m.isPending}>Créer la classe</button>
      </form>
      <p className="mt-1 text-xs text-slate-500">Une classe affectée à un niveau reçoit un dossier par matière de ce niveau.</p>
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
    <Card title="Niveaux et matières de chaque niveau">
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
        <input className={input} placeholder="Nouveau niveau (ex. 6e)" value={label} onChange={(e) => setLabel(e.target.value)} />
        <button type="button" className={btn2} disabled={!label.trim()} onClick={() => { setDraft([...draft, { code: label.trim(), label: label.trim(), subjects: [] }]); setLabel(""); }}>Ajouter le niveau</button>
        <button type="button" className={btn} disabled={save.isPending} onClick={() => save.mutate(draft)}>Enregistrer</button>
      </div>
      <p className="mt-1 text-xs text-slate-500">En enregistrant, chaque classe reçoit les dossiers manquants. Un dossier n'est jamais supprimé : il peut contenir des chapitres et le travail des élèves.</p>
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
    <Card title="Dossiers des classes et enseignants">
      <p className="mb-3 text-xs text-slate-500">Chaque dossier (classe × matière) est confié à un enseignant, qui y gère ensuite ses chapitres.</p>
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
                    <option value="">Sans enseignant</option>
                    {teachers.map((t) => <option key={t.id} value={t.id}>{t.display_name}</option>)}
                  </select>
                </div>
              ))}
            </div>
          );
        })}
      </div>
      <p className="mb-2 text-sm font-medium text-slate-700">Ajouter un dossier à une classe</p>
      <form className="space-y-2" onSubmit={(e: FormEvent) => { e.preventDefault(); m.mutate(); }}>
        <div className="flex flex-wrap gap-2">
          <select className={input} value={group} onChange={(e) => setGroup(e.target.value)}>
            <option value="">Classe…</option>
            {d.groups.map((g) => <option key={g.id} value={g.id}>{g.label}</option>)}
          </select>
          <select className={input} value={subject} onChange={(e) => setSubject(e.target.value)}>
            <option value="">Matière…</option>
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
        <button className={btn} disabled={!group || !subject || m.isPending}>Créer le dossier</button>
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
  const create = useMutation({
    mutationFn: () => post<Credential>("/api/administration/users", { display_name: name, role, group_id: role === "student" && group ? group : null }),
    onSuccess: (c) => { setName(""); onCards([c]); onDone(); },
  });
  const reset = useMutation({ mutationFn: (id: string) => post<Credential>(`/api/administration/users/${id}/reset-code`, {}), onSuccess: (c) => onCards([c]) });
  const groupLabel = (id: string) => d.groups.find((g) => g.id === id)?.label ?? "";
  const list = d.users.filter((u) => (filter === "admin" ? u.role === "admin" : u.role === filter));
  return (
    <Card title="Personnes">
      <form className="mb-4 flex flex-wrap gap-2" onSubmit={(e: FormEvent) => { e.preventDefault(); create.mutate(); }}>
        <select className={input} value={role} onChange={(e) => setRole(e.target.value)}>
          <option value="student">Élève</option>
          <option value="teacher">Enseignant</option>
          <option value="school_admin">Responsable</option>
        </select>
        <input className={input} placeholder="Prénom Nom" value={name} onChange={(e) => setName(e.target.value)} />
        {role === "student" && (
          <select className={input} value={group} onChange={(e) => setGroup(e.target.value)}>
            <option value="">Classe…</option>
            {d.groups.map((g) => <option key={g.id} value={g.id}>{g.label}</option>)}
          </select>
        )}
        <button className={btn} disabled={!name.trim() || create.isPending}>Créer le compte</button>
      </form>
      {create.error && <ErrorBox error={create.error} />}
      <div className="mb-2 flex gap-2 text-sm">
        {(["student", "teacher", "admin"] as const).map((r) => (
          <button key={r} type="button" onClick={() => setFilter(r)} className={`rounded-full px-3 py-0.5 ${filter === r ? "bg-brand-50 text-brand-700 ring-1 ring-brand-200" : "text-slate-600 hover:bg-slate-50"}`}>
            {ROLE[r]}s ({d.users.filter((u) => u.role === r).length})
          </button>
        ))}
      </div>
      <table className="w-full text-sm">
        <tbody>
          {list.map((u) => (
            <tr key={u.id} className="border-t border-slate-100">
              <td className="py-1">{u.display_name}</td>
              <td className="py-1 font-mono text-xs text-slate-500">{u.username}</td>
              <td className="py-1 text-slate-500">{u.groups.map(groupLabel).join(", ")}</td>
              <td className="py-1 text-right">
                <button type="button" className="text-xs text-brand-700 hover:underline" onClick={() => reset.mutate(u.id)}>Nouveau code</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {reset.error && <ErrorBox error={reset.error} />}
    </Card>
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
    <Card title="Importer un tableur (CSV)">
      <p className="mb-2 text-sm text-slate-600">Exportez la liste depuis votre tableur ou votre logiciel de scolarité, au format CSV. Les colonnes sont reconnues en français, anglais, espagnol et portugais ; vous pouvez corriger la correspondance avant d'importer. Un matricule déjà connu met à jour l'élève au lieu de le créer deux fois.</p>
      <div className="flex flex-wrap items-center gap-2">
        <input type="file" accept=".csv,text/csv,text/plain" onChange={(e) => void onFile(e.target.files?.[0])} className="text-sm" />
        <select className={input} value={defaultRole} onChange={(e) => setDefaultRole(e.target.value)}>
          <option value="student">Comptes élèves par défaut</option>
          <option value="teacher">Comptes enseignants par défaut</option>
        </select>
        <button type="button" className={btn2} disabled={!content || preview.isPending} onClick={() => preview.mutate(mapping)}>Aperçu</button>
      </div>
      {preview.error && <ErrorBox error={preview.error} />}
      {p && (
        <div className="mt-4 space-y-3">
          <div className="flex flex-wrap gap-3 text-sm">
            {p.fields.map((f) => (
              <label key={f} className="flex items-center gap-1">
                <span className="text-slate-600">{FIELD[f] ?? f}</span>
                <select className={input} value={mapping?.[f] ?? ""} onChange={(e) => remap(f, e.target.value)}>
                  <option value="">—</option>
                  {p.headers.map((h, i) => <option key={i} value={i}>{h}</option>)}
                </select>
              </label>
            ))}
          </div>
          <table className="w-full text-xs">
            <thead><tr>{p.headers.map((h, i) => <th key={i} className="text-left text-slate-500">{h}</th>)}</tr></thead>
            <tbody>{p.rows.map((r, i) => <tr key={i} className="border-t border-slate-100">{r.map((c, j) => <td key={j} className="py-0.5 pr-2">{c}</td>)}</tr>)}</tbody>
          </table>
          <p className="text-sm">{p.total} lignes : <b>{p.to_create}</b> comptes à créer, <b>{p.to_update}</b> à mettre à jour.</p>
          {p.errors.length > 0 && <ul className="text-xs text-amber-700">{p.errors.map((e) => <li key={e}>{e}</li>)}</ul>}
          <button type="button" className={btn} disabled={commit.isPending || commit.isSuccess} onClick={() => commit.mutate()}>Importer</button>
          {commit.error && <ErrorBox error={commit.error} />}
          {commit.data && (
            <p className="text-sm text-emerald-700">
              {commit.data.created.length} comptes créés, {commit.data.updated} mis à jour
              {commit.data.groups_created.length > 0 && `, classes créées : ${commit.data.groups_created.join(", ")}`}. Les cartes de connexion sont prêtes ci-dessous.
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
    <Card title={`Cartes de connexion (${cards.length})`}>
      <div className="mb-3 flex gap-2 print:hidden">
        <button type="button" className={btn} onClick={() => window.print()}>Imprimer les cartes</button>
        <button type="button" className={btn2} onClick={onClear}>Effacer</button>
        <p className="self-center text-xs text-slate-500">Les codes ne sont affichés qu'une fois : imprimez-les avant de quitter la page.</p>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 print:grid-cols-2">
        {cards.map((c) => (
          <div key={c.user_id} className="flex break-inside-avoid items-center gap-3 rounded-lg border border-dashed border-slate-400 p-3">
            <QR text={`${origin}/connexion?u=${encodeURIComponent(c.username)}`} />
            <div className="text-sm">
              <div className="font-semibold">{c.display_name}</div>
              <div className="text-xs text-slate-500">{ROLE[c.role] ?? c.role}{c.group ? ` · ${c.group}` : ""}</div>
              <div className="mt-1">Identifiant : <span className="font-mono">{c.username}</span></div>
              <div>Code : <span className="font-mono text-base font-bold tracking-widest">{c.code}</span></div>
              <div className="text-xs text-slate-500">{origin.replace(/^https?:\/\//, "")}</div>
            </div>
          </div>
        ))}
      </div>
    </Card>
  );
}
