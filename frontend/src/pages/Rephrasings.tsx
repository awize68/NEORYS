import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Card, ErrorBox, Loading, Pill, Tag } from "../components/ui";
import { api } from "../lib/api";
import { t } from "../i18n";

const PACK = "maths-equations-inequations-1";

interface Item {
  id: string;
  ladder: string;
  target: string | null;
  field: string;
  field_label: string;
  source_text: string;
  text: string;
  sources: { id: string; title: string; text: string; cited: boolean }[];
  status: "proposed" | "validated" | "rejected";
  guard: string | null;
  current: boolean;
  model: string | null;
}

const STATUS: Record<Item["status"], { label: string; cls: string }> = {
  proposed: { get label() { return t("rq.title"); }, cls: "bg-amber-50 text-amber-800 ring-amber-200" },
  validated: { get label() { return t("reph.validated"); }, cls: "bg-emerald-50 text-emerald-800 ring-emerald-200" },
  rejected: { get label() { return t("reph.rejected"); }, cls: "bg-slate-100 text-slate-600 ring-slate-200" },
};

/** Reformulations d'indices préparées la nuit par le modèle local, appuyées sur le cours : l'enseignant valide,
 * corrige ou rejette. Seules les reformulations validées sont servies aux élèves (instantanément). */
export default function RephrasingsPage() {
  const qc = useQueryClient();
  const [filter, setFilter] = useState<"" | Item["status"]>("proposed");
  const q = useQuery({
    queryKey: ["rephrasings", filter],
    queryFn: () => api<{ counts: Record<string, number>; items: Item[] }>(`/api/packs/${PACK}/rephrasings${filter ? `?status=${filter}` : ""}`),
  });
  const decide = useMutation({
    mutationFn: (b: { id: string; decision: "validate" | "modify" | "reject"; text?: string }) =>
      api(`/api/packs/${PACK}/rephrasings/${b.id}/decision`, { method: "POST", body: JSON.stringify(b) }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["rephrasings"] });
      void qc.invalidateQueries({ queryKey: ["review-queue"] });
    },
  });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const { counts, items } = q.data!;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">{t("reph.title")}</h1>
        <p className="text-sm text-slate-500">
          {t("reph.intro")}
        </p>
      </div>
      <div className="flex gap-2 text-sm">
        {(["proposed", "validated", "rejected", ""] as const).map((s) => (
          <button key={s || "all"} type="button" onClick={() => setFilter(s)} className={`rounded-md px-3 py-1 ${filter === s ? "bg-brand-50 font-medium text-brand-700" : "text-slate-600 hover:bg-slate-100"}`}>
            {s ? `${STATUS[s].label} (${counts[s] ?? 0})` : t("reph.all")}
          </button>
        ))}
      </div>
      {items.length === 0 && <p className="text-sm text-slate-500">{filter === "proposed" ? t("reph.emptyProposed") : t("reph.empty")}</p>}
      <div className="space-y-4">
        {items.map((it) => (
          <Row key={it.id} it={it} busy={decide.isPending && decide.variables?.id === it.id} onDecide={(decision, text) => decide.mutate({ id: it.id, decision, text })} />
        ))}
      </div>
    </div>
  );
}

function Row({ it, busy, onDecide }: { it: Item; busy: boolean; onDecide: (d: "validate" | "modify" | "reject", text?: string) => void }) {
  const [draft, setDraft] = useState(it.text);
  const edited = draft.trim() !== it.text.trim();
  return (
    <Card
      title={`${it.target ?? it.ladder} · ${it.field_label}`}
      actions={
        <span className="flex items-center gap-2">
          {!it.current && <Pill cls="bg-rose-50 text-rose-700 ring-rose-200">{t("reph.stale")}</Pill>}
          <Pill cls={STATUS[it.status].cls}>{STATUS[it.status].label}</Pill>
        </span>
      }
    >
      <div className="grid gap-4 text-sm md:grid-cols-2">
        <div>
          <p className="text-xs font-medium text-slate-500">{t("reph.packHint")}</p>
          <p className="mt-1 whitespace-pre-line text-slate-700">{it.source_text}</p>
          {it.sources.length > 0 && (
            <details className="mt-2 text-xs text-slate-500">
              <summary className="cursor-pointer">{t("reph.passages")}</summary>
              {it.sources.map((s) => (
                <p key={s.id} className="mt-1">
                  <span className={s.cited ? "font-medium text-slate-700" : ""}>[{s.id}] § {s.title}{s.cited ? ` ${t("reph.used")}` : ""}</span> : {s.text}
                </p>
              ))}
            </details>
          )}
        </div>
        <div>
          <p className="flex items-center gap-2 text-xs font-medium text-slate-500">
            <Tag kind="ai" /> {t("reph.proposal")} {it.model ? `(${it.model})` : ""}
          </p>
          <textarea value={draft} onChange={(e) => setDraft(e.target.value)} rows={4} className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1" />
          {it.guard && <p className="text-xs text-rose-700">{t("reph.guard", { g: it.guard })}</p>}
          <div className="mt-2 flex gap-2">
            <button type="button" disabled={busy} onClick={() => (edited ? onDecide("modify", draft) : onDecide("validate"))} className="rounded-md bg-brand-600 px-3 py-1 text-white hover:bg-brand-700 disabled:opacity-50">
              {edited ? t("reph.fixValidate") : t("ana.validate")}
            </button>
            {it.status !== "rejected" && (
              <button type="button" disabled={busy} onClick={() => onDecide("reject")} className="rounded-md px-3 py-1 text-slate-600 hover:bg-slate-100 disabled:opacity-50">
                {t("ana.reject")}
              </button>
            )}
          </div>
        </div>
      </div>
    </Card>
  );
}
