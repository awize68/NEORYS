import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Card, ErrorBox, Loading } from "../components/ui";
import { api } from "../lib/api";

interface AuditRow {
  at: string;
  actor: string;
  action: string;
  object_type: string | null;
  details: Record<string, unknown> | null;
}

export default function Admin() {
  const qc = useQueryClient();
  const audit = useQuery({ queryKey: ["audit"], queryFn: () => api<AuditRow[]>("/api/admin/audit") });
  const reset = useMutation({
    mutationFn: () => api<{ summary: string }>("/api/admin/reset-demo", { method: "POST" }),
    onSuccess: () => qc.invalidateQueries(),
  });
  const reload = useMutation({
    mutationFn: () => api<{ summary: string }>("/api/admin/packs/reload", { method: "POST" }),
    onSuccess: () => qc.invalidateQueries(),
  });
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold text-slate-900">Administration</h1>
      <Card title="Démonstration">
        <div className="flex flex-wrap gap-3">
          <button type="button" onClick={() => reset.mutate()} disabled={reset.isPending} className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50">
            Réinitialiser la base de démonstration
          </button>
          <button type="button" onClick={() => reload.mutate()} disabled={reload.isPending} className="rounded-md border border-slate-300 px-4 py-2 text-sm hover:bg-slate-50 disabled:opacity-50">
            Recharger le pack depuis les fichiers YAML
          </button>
        </div>
        {(reset.data || reload.data) && <p className="mt-3 text-sm text-emerald-700">{(reset.data ?? reload.data)!.summary}</p>}
        {(reset.error || reload.error) && <ErrorBox error={reset.error ?? reload.error} />}
      </Card>
      <Card title="Journal (200 dernières entrées)">
        {audit.isLoading ? (
          <Loading />
        ) : (
          <table className="w-full text-xs">
            <tbody>
              {audit.data?.map((r, i) => (
                <tr key={i} className="border-t border-slate-100">
                  <td className="py-1 pr-3 text-slate-500">{new Date(r.at).toLocaleString("fr-FR")}</td>
                  <td className="py-1 pr-3 font-mono">{r.actor}</td>
                  <td className="py-1 pr-3">{r.action}</td>
                  <td className="py-1 text-slate-500">{r.details ? JSON.stringify(r.details) : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}
