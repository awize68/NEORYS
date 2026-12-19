import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ErrorBox, Loading } from "../components/ui";
import { fmtDate, t } from "../i18n";
import { api, tokenStore } from "../lib/api";

/* Dossier « Cours » de l'élève (espace Vie de classe) : un dossier par matière, puis un sous-dossier par professeur
 * avec les cours qu'il a rendus visibles. Chaque cours s'ouvre, et mène au chapitre NEORYS pour s'exercer avec le
 * tuteur. Le cahier de textes, lui, reste réservé au travail à faire. */

interface LibSubject { code: string; label: string; course: string; teachers: string[]; documents: number }
interface Doc {
  id: string; title: string; filename: string | null; mime_type: string; size_bytes: number | null; uploaded_at: string | null;
  version: number; chapter: { code: string; title: string } | null;
}
interface SubjectOut {
  code: string; label: string; course: string; folders: { teacher: string | null; documents: Doc[] }[]; other: Doc[];
  chapters: { code: string; title: string }[];
}

const kind = (mime: string) =>
  mime.includes("pdf") ? "PDF" : mime.includes("word") ? "Word" : mime.includes("presentation") ? "PowerPoint" : mime.includes("markdown") ? t("lib.text") : t("lib.file");

export function CourseLibraryPage() {
  const q = useQuery({ queryKey: ["library"], queryFn: () => api<{ subjects: LibSubject[] }>("/api/me/library") });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const subjects = q.data!.subjects;
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold text-slate-900">{t("lib.title")}</h1>
      <p className="text-sm text-slate-600">{t("lib.intro")}</p>
      {subjects.length === 0 && <p className="text-sm text-slate-500">{t("student.noClass")}</p>}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
        {subjects.map((s) => (
          <Link key={s.code} to={`/mes-cours/${s.code}`} className="flex flex-col items-center rounded-xl border border-slate-200 bg-white p-4 text-center shadow-sm hover:border-brand-300 hover:shadow">
            <span className="text-4xl" aria-hidden>📁</span>
            <span className="mt-2 font-semibold text-slate-900">{s.label}</span>
            <span className="text-xs text-slate-500">{t("lib.count", { count: s.documents })}</span>
            {s.teachers.length > 0 && <span className="mt-1 text-xs text-slate-400"><bdi>{s.teachers.join(", ")}</bdi></span>}
          </Link>
        ))}
      </div>
    </div>
  );
}

function OpenButton({ doc }: { doc: Doc }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const open = async () => {
    setBusy(true);
    setErr(null);
    const w = window.open("", "_blank");
    try {
      const token = tokenStore.get();
      const r = await fetch(`/api/me/library/files/${doc.id}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
      if (!r.ok) throw new Error(t("lib.unavailable"));
      const url = URL.createObjectURL(await r.blob());
      if (w) w.location.href = url;
      else window.location.href = url;
    } catch (e) {
      w?.close();
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <button type="button" onClick={open} disabled={busy} className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50">
        {busy ? t("common.loading") : `📄 ${t("lib.open")}`}
      </button>
      {err != null && <span className="text-xs text-rose-600">{err instanceof Error ? err.message : t("lib.unavailable")}</span>}
    </>
  );
}

function DocRow({ doc, courseCode }: { doc: Doc; courseCode: string }) {
  const practice = doc.chapter ? `/moi/cours/${courseCode}/chapitres/${doc.chapter.code}?onglet=exercer` : `/moi/dossiers/${courseCode}`;
  return (
    <li className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-white p-3">
      <div className="min-w-[14rem] flex-1">
        <p className="font-medium text-slate-900">{doc.title}</p>
        <p className="text-xs text-slate-500">
          {kind(doc.mime_type)}{doc.version > 1 ? ` · v${doc.version}` : ""}{doc.uploaded_at ? ` · ${fmtDate(doc.uploaded_at)}` : ""}
          {doc.chapter && <> · <bdi>{doc.chapter.title}</bdi></>}
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <OpenButton doc={doc} />
        <Link to={practice} className="rounded-md bg-violet-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-violet-700">🧭 {t("lib.practice")}</Link>
      </div>
    </li>
  );
}

interface MyCapsule {
  id: string;
  title: string;
  passages: number;
  decision: "valide" | "consolidation" | "remediation";
}

/** Capsules déjà faites dans la matière, à revoir (docs/28). Une capsule jamais proposée n'apparaît pas. */
function MyCapsules({ courseCode }: { courseCode: string }) {
  const q = useQuery({
    queryKey: ["my-capsules", courseCode],
    queryFn: () => api<{ capsules: MyCapsule[] }>(`/api/students/me/capsules?course=${encodeURIComponent(courseCode)}`),
  });
  const caps = q.data?.capsules ?? [];
  if (caps.length === 0) return null;
  return (
    <section className="space-y-2">
      <h2 className="text-lg font-semibold text-slate-800">✨ {t("lib.capsulesTitle")}</h2>
      <p className="text-sm text-slate-500">{t("lib.capsulesText")}</p>
      <ul className="space-y-2">
        {caps.map((c) => (
          <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white p-3">
            <span className="text-sm">
              <span className="font-medium text-slate-800">{c.title}</span>
              <span className="ms-2 text-xs text-slate-500">{t(`lib.capsuleState.${c.decision}`)}</span>
            </span>
            <Link to={`/moi/capsules/${c.id}?cours=${encodeURIComponent(courseCode)}`} className="rounded-md border border-violet-200 px-3 py-1 text-sm text-violet-700 hover:bg-violet-50">
              {t("lib.capsuleRedo")}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function CourseSubjectPage() {
  const { courseCode = "" } = useParams();
  const q = useQuery({ queryKey: ["library", courseCode], queryFn: () => api<SubjectOut>(`/api/me/library/${courseCode}`) });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const s = q.data!;
  const folders = s.folders.filter((f) => f.teacher || f.documents.length > 0);
  return (
    <div className="space-y-5">
      <Link to="/mes-cours" className="text-sm text-brand-700 hover:underline">{t("common.backTo", { label: t("lib.title") })}</Link>
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">📁 {s.label}</h1>
        <p className="text-sm text-slate-500"><bdi>{s.course}</bdi></p>
      </div>
      {folders.map((f, i) => (
        <section key={i} className="space-y-2">
          <h2 className="flex items-center gap-2 text-lg font-semibold text-slate-800">📂 <bdi>{f.teacher ?? t("lib.school")}</bdi></h2>
          {f.documents.length === 0 ? (
            <p className="text-sm text-slate-500">{t("lib.empty")}</p>
          ) : (
            <ul className="space-y-2">{f.documents.map((d) => <DocRow key={d.id} doc={d} courseCode={s.code} />)}</ul>
          )}
        </section>
      ))}
      {s.other.length > 0 && (
        <section className="space-y-2">
          <h2 className="text-lg font-semibold text-slate-800">📂 {t("lib.school")}</h2>
          <ul className="space-y-2">{s.other.map((d) => <DocRow key={d.id} doc={d} courseCode={s.code} />)}</ul>
        </section>
      )}
      <MyCapsules courseCode={s.code} />
      <section className="rounded-xl border border-violet-200 bg-violet-50 p-4">
        <h2 className="font-semibold text-violet-900">🧭 {t("lib.tutorTitle")}</h2>
        <p className="mt-1 text-sm text-violet-900/80">{t("lib.tutorText")}</p>
        <Link to={`/moi/dossiers/${s.code}`} className="mt-3 inline-block rounded-md bg-violet-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-violet-700">{t("lib.allChapters")}</Link>
      </section>
    </div>
  );
}
