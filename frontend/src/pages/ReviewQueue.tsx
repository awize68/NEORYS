import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Card, ErrorBox, Loading, Tag } from "../components/ui";
import { api, type CapsuleSummary } from "../lib/api";
import { EXTRACTION_KIND, EXTRACTION_KIND_ORDER, EXTRACTION_KIND_PLURAL } from "../lib/labels";

interface QueueItem {
  id: string;
  type: "extracted_item";
  kind: string;
  label: string;
  content: string;
  status: string;
  batch: boolean;
  reason: string | null;
  resource: { id: string; title: string };
  source: { anchor: string | null; quote: string | null; sourced: boolean };
  match: { code: string; label: string } | null;
}
interface QueueRephrasing {
  id: string;
  type: "rephrasing";
  ladder: string;
  target: string | null;
  field_label: string;
  source_text: string;
  text: string;
  batch: boolean;
  reason: string | null;
}
export interface ReviewQueue {
  course: { code: string; label: string };
  pack: string;
  counts: { total: number; batch: number; individual: number };
  items: QueueItem[];
  rephrasings: QueueRephrasing[];
  capsules: CapsuleSummary[];
}

export const reviewQueueKey = (course: string | undefined) => ["review-queue", course];

/** File « À valider » : tout ce que l'IA propose, au même endroit. Ce qui cite le document et se rattache au
 * référentiel existant se valide d'un geste (après relecture, en décochant ce qu'on écarte) ; ce qui créerait un
 * nouvel objet, n'est pas sourcé ou a été mis de côté se revoit un par un, dans le document. */
export default function ReviewQueuePage() {
  const { courseCode = "" } = useParams();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: reviewQueueKey(courseCode), queryFn: () => api<ReviewQueue>(`/api/courses/${courseCode}/review-queue`) });
  const [unchecked, setUnchecked] = useState<Set<string>>(new Set());
  const [done, setDone] = useState<string | null>(null);
  useEffect(() => setUnchecked(new Set()), [q.dataUpdatedAt]);

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["review-queue"] });
    void qc.invalidateQueries({ queryKey: ["resources"] });
    void qc.invalidateQueries({ queryKey: ["resource"] });
    void qc.invalidateQueries({ queryKey: ["referential"] });
    void qc.invalidateQueries({ queryKey: ["rephrasings"] });
  };
  const d = q.data;
  const batchItems = useMemo(() => d?.items.filter((i) => i.batch) ?? [], [d]);
  const batchReph = useMemo(() => d?.rephrasings.filter((r) => r.batch) ?? [], [d]);
  const selItems = batchItems.filter((i) => !unchecked.has(i.id)).map((i) => i.id);
  const selReph = batchReph.filter((r) => !unchecked.has(r.id)).map((r) => r.id);
  const selected = selItems.length + selReph.length;

  const validate = useMutation({
    mutationFn: () =>
      api<{ validated: { extracted_items: number; rephrasings: number } }>(`/api/courses/${courseCode}/review-queue/validate`, {
        method: "POST",
        body: JSON.stringify({ extracted_items: selItems, rephrasings: selReph }),
      }),
    onSuccess: (r) => {
      const n = r.validated.extracted_items + r.validated.rephrasings;
      setDone(`${n} élément${n > 1 ? "s" : ""} validé${n > 1 ? "s" : ""}. Ils sont dans votre référentiel, chacun relié à son passage source.`);
      refresh();
    },
  });
  const reject = useMutation({
    mutationFn: (it: QueueItem | QueueRephrasing) =>
      it.type === "rephrasing"
        ? api(`/api/packs/${d!.pack}/rephrasings/${it.id}/decision`, { method: "POST", body: JSON.stringify({ decision: "reject" }) })
        : api(`/api/extracted-items/${it.id}/decision`, { method: "POST", body: JSON.stringify({ decision: "reject" }) }),
    onSuccess: refresh,
  });

  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const toggle = (id: string) =>
    setUnchecked((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  const allIds = [...batchItems.map((i) => i.id), ...batchReph.map((r) => r.id)];
  const oneByOne = [...d!.items.filter((i) => !i.batch), ...d!.rephrasings.filter((r) => !r.batch)];

  return (
    <div className="space-y-6 pb-24">
      <div>
        <p className="text-sm text-slate-500">{d!.course.label}</p>
        <h1 className="text-2xl font-semibold text-slate-900">À valider</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-600">
          L'IA propose, vous décidez. Ce qui cite votre document et se rattache à votre référentiel peut être validé d'un coup, après relecture : décochez ce que vous
          ne voulez pas. Ce qui ajouterait une nouvelle notion ou compétence se revoit une par une.
        </p>
      </div>

      {done && <p className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-sm text-emerald-800">{done}</p>}
      {(validate.error || reject.error) && <ErrorBox error={validate.error ?? reject.error} />}

      {d!.counts.total === 0 ? (
        <Card title="Rien à valider">
          <p className="text-sm text-slate-600">
            Tout est à jour. Pour préparer un nouveau chapitre, importez votre cours dans{" "}
            <Link to={`/cours/${courseCode}/ressources`} className="text-brand-700 hover:underline">
              Préparer un chapitre
            </Link>{" "}
            : l'IA l'analyse et ses propositions arrivent ici.
          </p>
        </Card>
      ) : (
        <>
          {allIds.length > 0 && (
            <Card
              title={`Prêt à valider (${allIds.length})`}
              actions={
                <div className="flex gap-3 text-xs">
                  <button type="button" className="text-brand-700 hover:underline" onClick={() => setUnchecked(new Set())}>
                    Tout cocher
                  </button>
                  <button type="button" className="text-brand-700 hover:underline" onClick={() => setUnchecked(new Set(allIds))}>
                    Tout décocher
                  </button>
                </div>
              }
            >
              <div className="space-y-5">
                {EXTRACTION_KIND_ORDER.map((k) => {
                  const group = batchItems.filter((i) => i.kind === k);
                  if (group.length === 0) return null;
                  return (
                    <section key={k}>
                      <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">
                        {EXTRACTION_KIND_PLURAL[k]} ({group.length})
                      </h3>
                      <ul className="divide-y divide-slate-100">
                        {group.map((i) => (
                          <ItemRow key={i.id} i={i} checked={!unchecked.has(i.id)} onToggle={() => toggle(i.id)} onReject={() => reject.mutate(i)} busy={reject.isPending} />
                        ))}
                      </ul>
                    </section>
                  );
                })}
                {batchReph.length > 0 && (
                  <section>
                    <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Reformulations d'indices ({batchReph.length})</h3>
                    <ul className="divide-y divide-slate-100">
                      {batchReph.map((r) => (
                        <li key={r.id} className="flex items-start gap-3 py-2 text-sm">
                          <input type="checkbox" className="mt-1" checked={!unchecked.has(r.id)} onChange={() => toggle(r.id)} aria-label={`Valider la reformulation ${r.ladder}`} />
                          <div className="flex-1">
                            <p className="text-slate-900">{r.text}</p>
                            <p className="text-xs text-slate-500">
                              Indice d'origine ({r.field_label}) : « {r.source_text} »
                            </p>
                          </div>
                          <button type="button" disabled={reject.isPending} onClick={() => reject.mutate(r)} className="text-xs text-slate-500 hover:text-rose-700">
                            Rejeter
                          </button>
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
              </div>
            </Card>
          )}

          {d!.capsules.length > 0 && (
            <Card title={`Capsules à relire (${d!.capsules.length})`}>
              <p className="mb-2 text-xs text-slate-500">
                Une capsule est un parcours interactif de 8 minutes sur un besoin précis. Elle n'est proposée qu'aux élèves qui en ont besoin. Parcourez-la comme un
                élève, puis validez-la.
              </p>
              <ul className="divide-y divide-slate-100">
                {d!.capsules.map((c) => (
                  <li key={c.id} className="flex items-start justify-between gap-3 py-2 text-sm">
                    <div>
                      <p className="text-slate-900">{c.title}</p>
                      <p className="text-xs text-slate-500">
                        {c.target.kind === "prerequisite" ? `Prérequis${c.target.level ? ` de ${c.target.level}` : ""}` : "Erreur type"} : {c.target.label} ·{" "}
                        {c.activities.length} activité{c.activities.length > 1 ? "s" : ""}, {c.questions} questions ·{" "}
                        {c.origin === "ai" ? "préparée par l'IA" : "livrée avec le chapitre"}
                      </p>
                    </div>
                    <Link to={`/cours/${courseCode}/capsules/${c.id}`} className="shrink-0 rounded-md border border-slate-200 px-3 py-1 text-xs text-slate-700 hover:bg-slate-50">
                      Relire dans le lecteur
                    </Link>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          {oneByOne.length > 0 && (
            <Card title={`À revoir un par un (${oneByOne.length})`}>
              <ul className="divide-y divide-slate-100">
                {oneByOne.map((x) =>
                  x.type === "extracted_item" ? (
                    <li key={x.id} className="flex items-start justify-between gap-3 py-2 text-sm">
                      <div>
                        <p className="text-slate-900">
                          <span className="me-2 text-xs text-slate-500">{EXTRACTION_KIND[x.kind]}</span>
                          {x.label}
                        </p>
                        <p className="text-xs text-amber-700">{x.reason}</p>
                      </div>
                      <Link to={`/cours/${courseCode}/ressources/${x.resource.id}`} className="shrink-0 rounded-md border border-slate-200 px-3 py-1 text-xs text-slate-700 hover:bg-slate-50">
                        Revoir dans le document
                      </Link>
                    </li>
                  ) : (
                    <li key={x.id} className="flex items-start justify-between gap-3 py-2 text-sm">
                      <div>
                        <p className="text-slate-900">{x.text}</p>
                        <p className="text-xs text-amber-700">{x.reason}</p>
                      </div>
                      <Link to="/referentiel/reformulations" className="shrink-0 rounded-md border border-slate-200 px-3 py-1 text-xs text-slate-700 hover:bg-slate-50">
                        Revoir
                      </Link>
                    </li>
                  ),
                )}
              </ul>
            </Card>
          )}
        </>
      )}

      {allIds.length > 0 && (
        <div className="fixed inset-x-0 bottom-0 z-10 border-t border-slate-200 bg-white/95 backdrop-blur">
          <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-6 py-3">
            <p className="text-xs text-slate-500">Chaque élément validé est enregistré à votre nom, avec son passage source. Vous pourrez toujours le modifier.</p>
            <button
              type="button"
              disabled={selected === 0 || validate.isPending}
              onClick={() => validate.mutate()}
              className="shrink-0 rounded-md bg-emerald-600 px-5 py-2 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-40"
            >
              {validate.isPending ? "Validation…" : selected === 1 ? "Valider l'élément coché" : `Valider les ${selected} éléments cochés`}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function ItemRow({ i, checked, onToggle, onReject, busy }: { i: QueueItem; checked: boolean; onToggle: () => void; onReject: () => void; busy: boolean }) {
  return (
    <li className="flex items-start gap-3 py-2 text-sm">
      <input type="checkbox" className="mt-1" checked={checked} onChange={onToggle} aria-label={`Valider ${i.label}`} />
      <div className="min-w-0 flex-1">
        <p className="text-slate-900">
          {i.label}
          <span className="ms-2 align-middle">
            <Tag kind="ai" />
          </span>
        </p>
        <p className="text-xs text-slate-500">
          {i.match ? (
            <>
              Rattaché à <span className="font-medium text-slate-700">{i.match.label}</span>
            </>
          ) : (
            <>Gardé avec le document « {i.resource.title} »</>
          )}
          {i.source.quote && <span className="text-slate-400"> · cité : « {i.source.quote} »</span>}
        </p>
      </div>
      <button type="button" disabled={busy} onClick={onReject} className="shrink-0 text-xs text-slate-500 hover:text-rose-700">
        Rejeter
      </button>
    </li>
  );
}
