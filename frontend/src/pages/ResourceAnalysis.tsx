import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Card, ErrorBox, Loading, Pill, Tag } from "../components/ui";
import { api, type ExtractedItemOut, type ExtractionRunOut, type ResourceDetail } from "../lib/api";
import { EXTRACTION_KIND, EXTRACTION_KIND_ORDER, EXTRACTION_KIND_PLURAL, RESOURCE_STATUS, TABLE_LABEL } from "../lib/labels";

type Filter = "pending" | "validated" | "rejected" | "all";
const KIND_TABLE: Record<string, string | null> = {
  concept: "concept",
  definition: "concept",
  competency: "competency",
  objective: "competency",
  prerequisite: "prerequisite",
  misconception: "misconception",
  method: null,
  example: null,
  exercise: null,
};

/** Module 2 — vue d'analyse en deux colonnes : document source à gauche, propositions de l'IA à droite. */
export default function ResourceAnalysisPage() {
  const { courseCode = "", resourceId = "" } = useParams();
  const qc = useQueryClient();
  const key = ["resource", courseCode, resourceId];
  const q = useQuery({
    queryKey: key,
    queryFn: () => api<ResourceDetail>(`/api/courses/${courseCode}/resources/${resourceId}`),
    refetchInterval: (query) => (query.state.data?.resource.status === "extracting" ? 2000 : false),
  });
  const [selected, setSelected] = useState<string | null>(null);
  const [anchor, setAnchor] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("pending");

  const extract = useMutation({
    mutationFn: (force: boolean) =>
      api(`/api/courses/${courseCode}/resources/${resourceId}/extract${force ? "?force=true" : ""}`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
  });

  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const d = q.data!;
  const res = d.resource;
  const st = RESOURCE_STATUS[res.status];
  const run = d.runs.find((r) => r.id === d.current_run) ?? null;
  const sel = d.items.find((i) => i.id === selected) ?? null;
  const activeAnchor = sel?.source.anchor ?? anchor;
  const pending = d.items.filter((i) => i.status === "proposed" || i.status === "to_review").length;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Link to={`/cours/${courseCode}/ressources`} className="text-sm text-brand-700 hover:underline">
            ← Préparer un chapitre
          </Link>
          <h1 className="text-2xl font-semibold text-slate-900">{res.title}</h1>
          <p className="text-sm text-slate-500">
            {res.filename} · version {res.version}
            {d.versions.length > 1 && ` sur ${d.versions.length}`} · {d.chunks.length} blocs ·{" "}
            <Pill cls={st.cls}>{st.label}</Pill>
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs text-slate-500">
          {run && (
            <span title={run.llm_call ? `Appel journalisé ${run.llm_call}` : undefined}>
              Extraction {run.status === "failed" ? "échouée" : "du"} {new Date(run.started_at).toLocaleString("fr-FR")} ·{" "}
              {run.model ?? run.provider} · prompt {run.prompt}
            </span>
          )}
          {res.status !== "extracting" && (
            <button
              type="button"
              onClick={() => extract.mutate(res.status === "extracted" || res.status === "validated")}
              className="rounded-md border border-fuchsia-200 bg-fuchsia-50 px-3 py-1 font-medium text-fuchsia-700 hover:bg-fuchsia-100"
              title={
                res.status === "extracted" || res.status === "validated"
                  ? "Nouvelle extraction : les propositions encore en attente sont écartées, les décisions prises sont conservées"
                  : undefined
              }
            >
              {res.status === "pending" ? "Lancer l'analyse IA" : "Relancer l'analyse IA"}
            </button>
          )}
        </div>
      </div>

      {res.error && <ErrorBox error={res.error} />}
      {extract.error && <ErrorBox error={extract.error} />}
      {res.status === "extracting" && <ExtractionProgress run={run} />}
      {run && run.status === "succeeded" && run.error && (
        <p className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          Extraction partielle : {run.error}
        </p>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Document source" className="lg:sticky lg:top-20 lg:self-start">
          <DocumentView
            chunks={d.chunks}
            items={d.items}
            activeAnchor={activeAnchor}
            quote={sel ? { start: sel.source.start, end: sel.source.end } : null}
            onPick={(a) => {
              setSelected(null);
              setAnchor(a === anchor ? null : a);
            }}
          />
        </Card>

        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-sm">
              {(
                [
                  ["pending", `À valider (${pending})`],
                  ["validated", `Validés (${d.items.filter((i) => i.status === "validated").length})`],
                  ["rejected", `Rejetés (${d.items.filter((i) => i.status === "rejected").length})`],
                  ["all", `Tous (${d.items.length})`],
                ] as [Filter, string][]
              ).map(([f, label]) => (
                <button
                  key={f}
                  type="button"
                  onClick={() => setFilter(f)}
                  className={`rounded-md px-3 py-1 ${filter === f ? "bg-brand-600 text-white" : "text-slate-600 hover:bg-slate-100"}`}
                >
                  {label}
                </button>
              ))}
            </div>
            {anchor && (
              <button type="button" className="text-xs text-brand-700 hover:underline" onClick={() => setAnchor(null)}>
                Bloc {anchor} seulement · tout afficher
              </button>
            )}
          </div>
          <Legend />
          <ItemList
            d={d}
            filter={filter}
            anchor={anchor}
            selected={selected}
            onSelect={(id) => setSelected(id === selected ? null : id)}
            onDecided={() => {
              qc.invalidateQueries({ queryKey: key });
              qc.invalidateQueries({ queryKey: ["referential"] });
              qc.invalidateQueries({ queryKey: ["resources"] });
              qc.invalidateQueries({ queryKey: ["review-queue"] });
            }}
          />
        </div>
      </div>
    </div>
  );
}

function Legend() {
  return (
    <div className="flex flex-wrap gap-3 text-xs text-slate-500">
      <span className="inline-flex items-center gap-1">
        <span className="h-3 w-3 rounded border-2 border-dashed border-fuchsia-300 bg-fuchsia-50/40" /> Proposé par l'IA, en attente
      </span>
      <span className="inline-flex items-center gap-1">
        <span className="h-3 w-3 rounded border-2 border-emerald-400 bg-emerald-50" /> Validé par l'enseignant, dans le référentiel
      </span>
      <span className="inline-flex items-center gap-1">
        <span className="h-3 w-3 rounded border border-slate-200 bg-slate-50" /> Rejeté (conservé pour l'audit)
      </span>
    </div>
  );
}

function DocumentView({
  chunks,
  items,
  activeAnchor,
  quote,
  onPick,
}: {
  chunks: ResourceDetail["chunks"];
  items: ExtractedItemOut[];
  activeAnchor: string | null;
  quote: { start: number | null; end: number | null } | null;
  onPick: (anchor: string) => void;
}) {
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    items.forEach((i) => i.source.anchor && i.status !== "rejected" && (c[i.source.anchor] = (c[i.source.anchor] ?? 0) + 1));
    return c;
  }, [items]);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!activeAnchor) return;
    ref.current?.querySelector(`[data-anchor="${activeAnchor}"]`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [activeAnchor]);

  return (
    <div ref={ref} className="max-h-[75vh] space-y-1 overflow-y-auto pe-2 text-sm leading-relaxed">
      {chunks.map((c) => {
        const active = c.anchor === activeAnchor;
        const n = counts[c.anchor] ?? 0;
        let body: React.ReactNode = c.text;
        if (active && quote && quote.start != null && quote.end != null) {
          body = (
            <>
              {c.text.slice(0, quote.start)}
              <mark className="rounded bg-amber-200 px-0.5">{c.text.slice(quote.start, quote.end)}</mark>
              {c.text.slice(quote.end)}
            </>
          );
        }
        const base =
          c.kind === "heading"
            ? "pt-3 font-semibold text-slate-900"
            : c.kind === "exercise"
              ? "ps-4 text-slate-700 before:me-1 before:content-['✎']"
              : c.kind === "table" || c.kind === "list"
                ? "whitespace-pre-line text-slate-700"
                : "text-slate-700";
        return (
          <div
            key={c.anchor}
            data-anchor={c.anchor}
            onClick={() => onPick(c.anchor)}
            className={`group flex cursor-pointer gap-2 rounded-md px-2 py-1 ${active ? "bg-amber-50 ring-1 ring-amber-300" : "hover:bg-slate-50"}`}
          >
            <span className="mt-0.5 w-9 shrink-0 font-mono text-[10px] text-slate-300 group-hover:text-slate-500">{c.anchor}</span>
            <div className={`flex-1 ${base} ${c.kind === "table" ? "font-mono text-xs" : ""}`}>{body}</div>
            {n > 0 && (
              <span className="mt-0.5 h-5 shrink-0 rounded-full bg-fuchsia-100 px-1.5 text-[10px] font-medium leading-5 text-fuchsia-700" title={`${n} élément(s) extrait(s) de ce bloc`}>
                {n}
              </span>
            )}
          </div>
        );
      })}
    </div>
  );
}

function ItemList({
  d,
  filter,
  anchor,
  selected,
  onSelect,
  onDecided,
}: {
  d: ResourceDetail;
  filter: Filter;
  anchor: string | null;
  selected: string | null;
  onSelect: (id: string) => void;
  onDecided: () => void;
}) {
  const visible = d.items.filter(
    (i) =>
      (filter === "all" ||
        (filter === "pending" && (i.status === "proposed" || i.status === "to_review")) ||
        i.status === filter) &&
      (!anchor || i.source.anchor === anchor),
  );
  if (d.items.length === 0)
    return <p className="text-sm text-slate-500">Aucune proposition pour l'instant. Lancez l'analyse IA du document.</p>;
  if (visible.length === 0)
    return (
      <p className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800">
        {filter === "pending" ? "Toutes les propositions ont été traitées." : "Aucun élément dans cette vue."}
      </p>
    );
  return (
    <div className="space-y-5">
      {EXTRACTION_KIND_ORDER.map((k) => {
        const group = visible.filter((i) => i.kind === k);
        if (group.length === 0) return null;
        return (
          <section key={k}>
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
              {EXTRACTION_KIND_PLURAL[k]} ({group.length})
            </h3>
            <div className="space-y-2">
              {group.map((i) => (
                <ItemCard key={i.id} it={i} d={d} active={i.id === selected} onSelect={() => onSelect(i.id)} onDecided={onDecided} />
              ))}
            </div>
          </section>
        );
      })}
    </div>
  );
}

function ItemCard({
  it,
  d,
  active,
  onSelect,
  onDecided,
}: {
  it: ExtractedItemOut;
  d: ResourceDetail;
  active: boolean;
  onSelect: () => void;
  onDecided: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [label, setLabel] = useState(it.label);
  const [content, setContent] = useState(it.content);
  const [kind, setKind] = useState<string>(it.kind);
  const [target, setTarget] = useState<string>(it.match?.code ?? "__new__");
  const [confirmUnsourced, setConfirmUnsourced] = useState(false);
  const decide = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api(`/api/extracted-items/${it.id}/decision`, { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => {
      setEditing(false);
      onDecided();
    },
  });

  const table = KIND_TABLE[kind];
  const candidates = d.catalog.filter((c) => c.table === table);
  const pendingState = it.status === "proposed" || it.status === "to_review";
  const frame =
    it.status === "validated"
      ? "border-2 border-emerald-300 bg-white"
      : it.status === "rejected"
        ? "border border-slate-200 bg-slate-50 opacity-70"
        : "border-2 border-dashed border-fuchsia-200 bg-fuchsia-50/30";

  const targetArgs = () =>
    table === null ? {} : target === "__new__" ? { as_new: true } : target !== it.match?.code ? { target_code: target } : {};

  return (
    <article className={`rounded-lg p-3 text-sm ${frame} ${active ? "ring-2 ring-amber-300" : ""}`}>
      <div className="flex items-start justify-between gap-3">
        <button type="button" onClick={onSelect} className="text-start" title="Montrer le passage source">
          <span className="font-medium text-slate-900">{it.label}</span>
        </button>
        <div className="flex shrink-0 items-center gap-1">
          {it.status === "validated" ? (
            <>
              <Tag kind="teacher" />
              <Pill cls="bg-emerald-50 text-emerald-700 ring-emerald-200">Validé</Pill>
            </>
          ) : it.status === "rejected" ? (
            <Pill cls="bg-slate-100 text-slate-500 ring-slate-200">Rejeté</Pill>
          ) : (
            <>
              <Tag kind="ai" />
              <Pill cls={it.status === "to_review" ? "bg-orange-50 text-orange-700 ring-orange-200" : "bg-fuchsia-50 text-fuchsia-700 ring-fuchsia-200"}>
                {it.status === "to_review" ? "À réviser" : "Proposé par l'IA"}
              </Pill>
            </>
          )}
        </div>
      </div>

      {it.content && it.content !== it.label && <p className="mt-1 whitespace-pre-line text-slate-700">{it.content}</p>}
      {it.rationale && <p className="mt-1 text-xs italic text-slate-500">IA : {it.rationale}</p>}

      <div className="mt-2 space-y-1 text-xs">
        {it.source.sourced ? (
          <button type="button" onClick={onSelect} className="text-start text-slate-500 hover:text-slate-800">
            Source <span className="font-mono">{it.source.anchor}</span> : « {it.source.quote} »
          </button>
        ) : (
          <p className="text-rose-700">
            ⚠ Non sourcé : la citation donnée par l'IA (« {it.source.quote} ») est introuvable dans le document.
          </p>
        )}
        {it.status === "validated" && it.merged ? (
          it.merged.code ? (
            <p className="text-emerald-700">
              Dans le référentiel : <span className="font-mono">{it.merged.code}</span> ({TABLE_LABEL[it.merged.table ?? ""]}),
              lié à ce passage{it.edited ? " · modifié par l'enseignant" : ""}
            </p>
          ) : null
        ) : it.status === "validated" ? (
          <p className="text-emerald-700">Rattaché à la ressource ({EXTRACTION_KIND[it.kind].toLowerCase()}).</p>
        ) : table === null ? (
          <p className="text-slate-500">Sera rattaché à la ressource (pas d'objet de référentiel pour ce type).</p>
        ) : it.match ? (
          <p className="text-slate-600">
            Correspond à <span className="font-mono font-medium">{it.match.code}</span> {it.match.label}
            <span className="text-slate-400">
              {" "}
              · rapprochement {it.match.method === "ai" ? "proposé par l'IA" : it.match.method === "lexical" ? "lexical" : "de l'enseignant"}
            </span>
          </p>
        ) : (
          <p className="text-slate-600">Nouvel objet : sera créé comme {TABLE_LABEL[table]} dans le référentiel.</p>
        )}
      </div>

      {editing && (
        <div className="mt-3 space-y-2 rounded-md border border-slate-200 bg-white p-3">
          <div className="grid grid-cols-3 gap-2">
            <label className="col-span-1 text-xs text-slate-500">
              Type
              <select value={kind} onChange={(e) => setKind(e.target.value)} className="mt-0.5 w-full rounded border border-slate-200 px-2 py-1 text-sm">
                {EXTRACTION_KIND_ORDER.map((k) => (
                  <option key={k} value={k}>
                    {EXTRACTION_KIND[k]}
                  </option>
                ))}
              </select>
            </label>
            <label className="col-span-2 text-xs text-slate-500">
              Intitulé
              <input value={label} onChange={(e) => setLabel(e.target.value)} className="mt-0.5 w-full rounded border border-slate-200 px-2 py-1 text-sm" />
            </label>
          </div>
          <label className="block text-xs text-slate-500">
            Contenu
            <textarea value={content} onChange={(e) => setContent(e.target.value)} rows={3} className="mt-0.5 w-full rounded border border-slate-200 px-2 py-1 text-sm" />
          </label>
          {table && (
            <label className="block text-xs text-slate-500">
              Dans le référentiel
              <select value={target} onChange={(e) => setTarget(e.target.value)} className="mt-0.5 w-full rounded border border-slate-200 px-2 py-1 text-sm">
                <option value="__new__">Créer un nouvel objet ({TABLE_LABEL[table]})</option>
                {candidates.map((c) => (
                  <option key={c.code} value={c.code}>
                    Rattacher à {c.code} — {c.label}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      )}

      {pendingState && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {!it.source.sourced && (
            <label className="flex items-center gap-1 text-xs text-rose-700">
              <input type="checkbox" checked={confirmUnsourced} onChange={(e) => setConfirmUnsourced(e.target.checked)} />
              Je confirme cet élément malgré l'absence de source
            </label>
          )}
          {editing ? (
            <>
              <button
                type="button"
                disabled={decide.isPending}
                onClick={() =>
                  decide.mutate({ decision: "modify", label, content, kind, confirm_unsourced: confirmUnsourced, ...targetArgs() })
                }
                className="rounded-md bg-emerald-600 px-3 py-1 text-xs font-medium text-white hover:bg-emerald-700"
              >
                Enregistrer et valider
              </button>
              <button type="button" onClick={() => setEditing(false)} className="rounded-md px-3 py-1 text-xs text-slate-600 hover:bg-slate-100">
                Annuler
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                disabled={decide.isPending || (!it.source.sourced && !confirmUnsourced)}
                onClick={() => decide.mutate({ decision: "validate", confirm_unsourced: confirmUnsourced })}
                className="rounded-md bg-emerald-600 px-3 py-1 text-xs font-medium text-white hover:bg-emerald-700 disabled:opacity-40"
              >
                Valider
              </button>
              <button type="button" onClick={() => setEditing(true)} className="rounded-md border border-slate-200 px-3 py-1 text-xs text-slate-700 hover:bg-slate-50">
                Modifier
              </button>
              <button
                type="button"
                disabled={decide.isPending}
                onClick={() => decide.mutate({ decision: "reject" })}
                className="rounded-md border border-slate-200 px-3 py-1 text-xs text-rose-700 hover:bg-rose-50"
              >
                Rejeter
              </button>
              {it.status !== "to_review" && (
                <button
                  type="button"
                  disabled={decide.isPending}
                  onClick={() => decide.mutate({ decision: "to_review" })}
                  className="rounded-md px-2 py-1 text-xs text-slate-500 hover:bg-slate-100"
                >
                  Plus tard
                </button>
              )}
            </>
          )}
        </div>
      )}
      {decide.error && <p className="mt-2 text-xs text-rose-700">{(decide.error as Error).message}</p>}
    </article>
  );
}

function formatDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  return m < 60 ? `${m} min ${String(s % 60).padStart(2, "0")} s` : `${Math.floor(m / 60)} h ${m % 60} min`;
}

function ExtractionProgress({ run }: { run: ExtractionRunOut | null }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, []);
  const total = run?.steps_total ?? 1;
  const done = run?.status === "running" ? run.steps_done : 0;
  const pct = Math.round((100 * done) / Math.max(total, 1));
  const elapsed = run ? (now - new Date(run.started_at).getTime()) / 1000 : 0;
  // estimation : durée moyenne des appels déjà faits × appels restants (les réponses en cache sont instantanées)
  const remaining = done > 0 ? (elapsed / done) * (total - done) : null;
  return (
    <div className="space-y-2 rounded-lg border border-sky-200 bg-sky-50 px-4 py-3 text-sm text-sky-800">
      <p>
        Analyse en cours : le modèle lit le document et propose des éléments. Cette page se met à jour toute seule.
        {run?.strategy === "focused" &&
          " Modèle local : le document est analysé par morceaux, ce qui peut prendre plusieurs minutes."}
      </p>
      {total > 1 && (
        <div className="flex items-center gap-3">
          <div className="h-2 flex-1 overflow-hidden rounded-full bg-sky-100">
            <div className="h-full rounded-full bg-sky-500 transition-all" style={{ width: `${pct}%` }} />
          </div>
          <span className="text-xs tabular-nums">
            appel {Math.min(done + 1, total)} sur {total}
          </span>
        </div>
      )}
      {run && (
        <p className="text-xs tabular-nums text-sky-700">
          Temps écoulé : {formatDuration(elapsed)}
          {remaining !== null
            ? ` · reste environ ${formatDuration(remaining)}`
            : " · estimation après le premier appel"}
        </p>
      )}
    </div>
  );
}
