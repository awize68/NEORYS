import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Card, ErrorBox, Loading, Pill } from "../components/ui";
import { api, type ResourceList, type ResourceOut } from "../lib/api";
import { RESOURCE_STATUS } from "../lib/labels";
import { t } from "../i18n";

/** Module 2 — liste des ressources du cours et import d'un document (PDF, DOCX). */
export default function ResourcesPage() {
  const { courseCode = "" } = useParams();
  const qc = useQueryClient();
  const key = ["resources", courseCode];
  const q = useQuery({
    queryKey: key,
    queryFn: () => api<ResourceList>(`/api/courses/${courseCode}/resources`),
    refetchInterval: (query) =>
      query.state.data?.resources.some((r) => r.status === "extracting") ? 2000 : false,
  });
  const fileRef = useRef<HTMLInputElement>(null);
  // Une analyse vient de finir : la file « À valider » (et son compteur dans le menu) se met à jour.
  const extracting = q.data?.resources.some((r) => r.status === "extracting") ?? false;
  useEffect(() => {
    if (!extracting) void qc.invalidateQueries({ queryKey: ["review-queue"] });
  }, [extracting, qc]);
  const [notice, setNotice] = useState<string | null>(null);
  // « Pour quelles classes ? » : toutes les classes de la progression cochées par défaut (aucune copie).
  const [unchecked, setUnchecked] = useState<string[]>([]);
  const planClasses = q.data?.classes ?? [];
  const chosen = planClasses.filter((c) => !unchecked.includes(c.code)).map((c) => c.code);

  const upload = useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      if (planClasses.length > 1) fd.append("classes", chosen.join(","));
      return api<{ created: boolean; resource: ResourceOut }>(`/api/courses/${courseCode}/resources`, {
        method: "POST",
        body: fd,
      });
    },
    onSuccess: (r) => {
      // L'analyse IA démarre dès l'import : un clic de moins, et rien n'entre au référentiel sans validation.
      const analyse = r.created && r.resource.status === "pending";
      setNotice(
        r.created
          ? `${r.resource.version > 1 ? `Nouvelle version (v${r.resource.version}) de « ${r.resource.title} » importée` : `« ${r.resource.title} » importé`}${analyse ? " : l'IA l'analyse, ses propositions arriveront dans « À valider »." : "."}`
          : `Ce fichier a déjà été importé (« ${r.resource.title} », v${r.resource.version}) : aucun doublon créé.`,
      );
      if (analyse) extract.mutate(r.resource);
      qc.invalidateQueries({ queryKey: key });
    },
  });

  const extract = useMutation({
    mutationFn: (r: ResourceOut) =>
      api(`/api/courses/${courseCode}/resources/${r.id}/extract`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
  });

  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const d = q.data!;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm text-slate-500">{d.course.label}</p>
          <h1 className="text-2xl font-semibold text-slate-900">Préparer un chapitre</h1>
          <p className="mt-1 max-w-2xl text-sm text-slate-600">
            Importez votre cours ou votre évaluation tel quel. L'IA repère les notions, compétences, méthodes et
            exercices et vous les propose dans « À valider » ; rien n'arrive aux élèves sans votre validation.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <Pill
            cls="bg-fuchsia-50 text-fuchsia-700 ring-fuchsia-200"
            title="Fournisseur du modèle de langage utilisé pour l'extraction"
          >
            IA : {d.llm.provider === "offline" ? "hors ligne (enregistrements)" : d.llm.model ?? d.llm.provider}
            {d.llm.local && " (local)"}
          </Pill>
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.docx,.pptx,.md"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) upload.mutate(f);
              e.target.value = "";
            }}
          />
          {planClasses.length > 1 && (
            <fieldset className="flex flex-wrap items-center gap-2 text-sm">
              <legend className="sr-only">{t("share.forWhich")}</legend>
              <span className="text-slate-600">{t("share.forWhich")}</span>
              {planClasses.map((c) => (
                <label key={c.code} className="inline-flex items-center gap-1">
                  <input type="checkbox" checked={!unchecked.includes(c.code)}
                    onChange={(e) => setUnchecked(e.target.checked ? unchecked.filter((x) => x !== c.code) : [...unchecked, c.code])} />
                  {c.label}
                </label>
              ))}
            </fieldset>
          )}
          <button
            type="button"
            disabled={upload.isPending || (planClasses.length > 1 && chosen.length === 0)}
            onClick={() => fileRef.current?.click()}
            className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50"
          >
            {upload.isPending ? "Import…" : "Importer un document"}
          </button>
        </div>
      </div>

      {notice && <p className="rounded-lg border border-sky-200 bg-sky-50 px-4 py-2 text-sm text-sky-800">{notice}</p>}
      {upload.error && <ErrorBox error={upload.error} />}
      {extract.error && <ErrorBox error={extract.error} />}

      <Card title={`Documents (${d.resources.length})`}>
        {d.resources.length === 0 ? (
          <p className="text-sm text-slate-500">
            Aucun document. Pour la démonstration, importez <code>data/demo/documents/cours-equations.docx</code>.
          </p>
        ) : (
          <table className="w-full text-sm">
            <thead className="text-start text-xs uppercase tracking-wide text-slate-400">
              <tr>
                <th className="pb-2">Document</th>
                <th className="pb-2">Version</th>
                <th className="pb-2">Importé le</th>
                <th className="pb-2">État</th>
                <th className="pb-2">Propositions</th>
                <th className="pb-2" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {d.resources.map((r) => {
                const st = RESOURCE_STATUS[r.status];
                const pending = (r.items.proposed ?? 0) + (r.items.to_review ?? 0);
                return (
                  <tr key={r.id} className="align-top">
                    <td className="py-2">
                      <Link to={`/cours/${courseCode}/ressources/${r.id}`} className="font-medium text-brand-700 hover:underline">
                        {r.title}
                      </Link>
                      <div className="text-xs text-slate-400">
                        {r.filename} · {r.mime_type.includes("pdf") ? "PDF" : r.mime_type.includes("word") ? "Word" : r.mime_type.includes("presentation") ? "PowerPoint" : "Markdown"}
                        {r.size_bytes ? ` · ${Math.round(r.size_bytes / 1024)} ko` : ""}
                      </div>
                      {planClasses.length > 1 && r.classes && (
                        <div className="text-xs text-slate-500">{t("share.classes", { classes: r.classes.map((c) => c.label).join(", ") })}</div>
                      )}
                      {r.error && <div className="mt-1 text-xs text-rose-600">{r.error}</div>}
                    </td>
                    <td className="py-2">v{r.version}</td>
                    <td className="py-2 text-slate-600">{new Date(r.uploaded_at).toLocaleString("fr-FR")}</td>
                    <td className="py-2">
                      <Pill cls={st.cls}>{st.label}</Pill>
                    </td>
                    <td className="py-2 text-slate-600">
                      {r.last_run?.status === "succeeded" ? (
                        <>
                          {pending > 0 && (
                            <Link to={`/cours/${courseCode}/a-valider`} className="font-medium text-amber-700 hover:underline">
                              {pending} à valider
                            </Link>
                          )}
                          {pending > 0 && " · "}
                          {r.items.validated ?? 0} validées · {r.items.rejected ?? 0} rejetées
                        </>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="py-2 text-end">
                      {(r.status === "pending" || r.status === "failed") && (
                        <button
                          type="button"
                          disabled={extract.isPending}
                          onClick={() => extract.mutate(r)}
                          className="rounded-md border border-fuchsia-200 bg-fuchsia-50 px-3 py-1 text-xs font-medium text-fuchsia-700 hover:bg-fuchsia-100"
                        >
                          {r.status === "failed" ? "Relancer l'analyse IA" : "Lancer l'analyse IA"}
                        </button>
                      )}
                      {r.status === "extracting" && (
                        <span className="text-xs text-sky-700">
                          analyse en cours…
                          {r.last_run && r.last_run.status === "running" && r.last_run.steps_total > 1 &&
                            ` ${r.last_run.steps_done}/${r.last_run.steps_total} appels`}
                        </span>
                      )}
                      {r.status === "extracted" && pending > 0 && (
                        <Link
                          to={`/cours/${courseCode}/a-valider`}
                          className="rounded-md bg-emerald-600 px-3 py-1 text-xs font-medium text-white hover:bg-emerald-700"
                        >
                          Valider les propositions
                        </Link>
                      )}
                      {(r.status === "extracted" || r.status === "validated") && (
                        <Link
                          to={`/cours/${courseCode}/ressources/${r.id}`}
                          className="ms-2 rounded-md border border-slate-200 px-3 py-1 text-xs text-slate-700 hover:bg-slate-50"
                        >
                          Voir le document
                        </Link>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}
