import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Card, ErrorBox, Loading, Pill, ValidationPill } from "../components/ui";
import { api, type Referential, type ReferentialCompetency } from "../lib/api";
import { DETECTOR, ROLE } from "../lib/labels";
import { t } from "../i18n";

const PACK = "maths-equations-inequations-1";
const BOX_W = 170;
const BOX_H = 78;
const COL_GAP = 48;
const ROW_GAP = 22;

export default function ReferentialPage() {
  const q = useQuery({ queryKey: ["referential", PACK], queryFn: () => api<Referential>(`/api/packs/${PACK}/referential`) });
  const [selected, setSelected] = useState("C5");
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const r = q.data!;
  const comp = r.competencies.find((c) => c.code === selected) ?? r.competencies[0];

  return (
    <div className="space-y-6">
      <div>
        <p className="text-sm text-slate-500">
          {t("ref.meta", { code: r.pack.code, v: r.pack.version, level: r.pack.level?.target, engine: r.pack.domain_engine })}
        </p>
        <h1 className="text-2xl font-semibold text-slate-900">{t("ref.title", { title: r.pack.title })}</h1>
      </div>

      <Card title={t("ref.graph")} actions={<span className="text-xs text-slate-500">{t("ref.graphHint")}</span>}>
        <Graph r={r} selected={comp.code} onSelect={setSelected} />
      </Card>

      <CompetencySheet c={comp} r={r} />

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title={t("ref.miscN", { n: r.misconceptions.length })}>
          <ul className="space-y-3 text-sm">
            {r.misconceptions.map((m) => (
              <li key={m.code}>
                <div className="flex items-start justify-between gap-2">
                  <span>
                    <span className="me-1 font-mono text-xs text-slate-500">{m.code}</span>
                    {m.label}
                  </span>
                  <ValidationPill status={m.validation_status} />
                </div>
                <p className="text-xs text-slate-500">
                  {m.competencies.join(", ")} · {t("ref.detection", { d: m.detectors.map((d) => DETECTOR[d.type] ?? d.type).join(" ; ") })} ·{" "}
                  {t("ref.treatedBy", { i: m.interventions.join(", ") })} · {t("ref.discriminatedBy", { a: m.discriminated_by.join(", ") || t("ref.noActivity") })}
                </p>
              </li>
            ))}
          </ul>
        </Card>
        <Card title={t("ref.interventionsN", { n: r.interventions.length })}>
          <ul className="space-y-3 text-sm">
            {r.interventions.map((i) => (
              <li key={i.code}>
                <span className="me-1 font-mono text-xs text-slate-500">{i.code}</span>
                <span className="font-medium">{i.label}</span>
                <p className="text-xs text-slate-500">
                  {t("ref.intvMeta", { t: i.targets.join(", "), r: i.activities.join(", ") || "—", v: i.verification.join(", ") })}
                </p>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}

function Graph({ r, selected, onSelect }: { r: Referential; selected: string; onSelect: (c: string) => void }) {
  const layout = useMemo(() => {
    const cols: Record<number, ReferentialCompetency[]> = {};
    r.competencies.forEach((c) => (cols[c.depth] ??= []).push(c));
    const pos: Record<string, { x: number; y: number }> = {};
    const prereqX = 0;
    r.prerequisites.forEach((p, i) => (pos[p.code] = { x: prereqX, y: i * (BOX_H + ROW_GAP) }));
    Object.entries(cols).forEach(([depth, list]) => {
      const x = (Number(depth) + 1) * (BOX_W + COL_GAP);
      list.forEach((c, i) => (pos[c.code] = { x, y: i * (BOX_H + ROW_GAP) + (Number(depth) % 2 ? 20 : 0) }));
    });
    const maxCol = Math.max(...Object.keys(cols).map(Number));
    const rows = Math.max(r.prerequisites.length, ...Object.values(cols).map((l) => l.length));
    return { pos, width: (maxCol + 2) * (BOX_W + COL_GAP), height: rows * (BOX_H + ROW_GAP) + 30 };
  }, [r]);
  const { pos } = layout;
  const sel = r.competencies.find((c) => c.code === selected);
  const edges: { from: string; to: string; kind: "req" | "pre" }[] = [];
  r.competencies.forEach((c) => {
    c.requires.forEach((q) => edges.push({ from: q, to: c.code, kind: "req" }));
    c.prerequisites.forEach((p) => edges.push({ from: p, to: c.code, kind: "pre" }));
  });
  const highlighted = (e: { from: string; to: string }) => e.to === selected || e.from === selected;

  return (
    <div className="overflow-x-auto">
      <svg width={layout.width} height={layout.height} className="min-w-full">
        <defs>
          <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M 0 0 L 10 5 L 0 10 z" fill="#94a3b8" />
          </marker>
        </defs>
        {edges.map((e, i) => {
          const a = pos[e.from];
          const b = pos[e.to];
          if (!a || !b) return null;
          const x1 = a.x + BOX_W;
          const y1 = a.y + BOX_H / 2;
          const x2 = b.x;
          const y2 = b.y + BOX_H / 2;
          const mid = (x1 + x2) / 2;
          return (
            <path
              key={i}
              d={`M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2 - 2} ${y2}`}
              fill="none"
              stroke={highlighted(e) ? "#2553e0" : e.kind === "pre" ? "#cbd5e1" : "#94a3b8"}
              strokeWidth={highlighted(e) ? 2 : 1.2}
              strokeDasharray={e.kind === "pre" ? "4 3" : undefined}
              markerEnd="url(#arrow)"
            />
          );
        })}
        {r.prerequisites.map((p) => (
          <g key={p.code} transform={`translate(${pos[p.code].x}, ${pos[p.code].y})`}>
            <rect width={BOX_W} height={BOX_H} rx={8} fill={sel?.prerequisites.includes(p.code) ? "#f1f5f9" : "#f8fafc"} stroke="#cbd5e1" strokeDasharray="4 3" />
            <text x={10} y={20} fontSize={11} fill="#64748b" fontWeight={600}>
              {p.code} · {t("ref.prereq")}
            </text>
            <foreignObject x={10} y={26} width={BOX_W - 20} height={BOX_H - 30}>
              <p className="text-[11px] leading-tight text-slate-600">{p.label}</p>
            </foreignObject>
          </g>
        ))}
        {r.competencies.map((c) => {
          const active = c.code === selected;
          return (
            <g key={c.code} transform={`translate(${pos[c.code].x}, ${pos[c.code].y})`} onClick={() => onSelect(c.code)} className="cursor-pointer">
              <rect width={BOX_W} height={BOX_H} rx={8} fill={active ? "#eef4ff" : "#ffffff"} stroke={active ? "#2553e0" : "#cbd5e1"} strokeWidth={active ? 2 : 1} />
              <text x={10} y={20} fontSize={12} fill="#172a63" fontWeight={700}>
                {c.code}
              </text>
              {c.coverage.discriminating === 0 && (
                <text x={BOX_W - 10} y={20} fontSize={10} fill="#b45309" textAnchor="end">
                  {t("ref.noDiscrim")}
                </text>
              )}
              <foreignObject x={10} y={26} width={BOX_W - 20} height={BOX_H - 30}>
                <p className="text-[11px] leading-tight text-slate-700">{c.label}</p>
              </foreignObject>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function CompetencySheet({ c, r }: { c: ReferentialCompetency; r: Referential }) {
  const miscs = r.misconceptions.filter((m) => c.misconceptions.includes(m.code));
  const intvs = r.interventions.filter((i) => c.interventions.includes(i.code));
  const byRole = ["discriminating", "practice", "remediation", "verification"].map((role) => ({
    role,
    list: c.activities.filter((a) => a.role === role),
  }));
  return (
    <Card
      title={
        <span>
          {t("ref.sheet", { code: c.code, label: c.label })}
        </span>
      }
      actions={
        <div className="flex items-center gap-2 text-xs text-slate-500">
          <span>v{c.version}</span>
          <ValidationPill status={c.validation_status} provenance={c.provenance_type} />
        </div>
      }
    >
      <div className="grid gap-6 md:grid-cols-3">
        <div className="space-y-4 text-sm">
          <p className="text-slate-600">{c.description}</p>
          <div>
            <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{t("ref.criteria")}</h3>
            <ul className="list-disc space-y-1 ps-5">
              {c.criteria.map((x) => (
                <li key={x}>{x}</li>
              ))}
            </ul>
          </div>
          <p className="text-xs text-slate-500">
            {t("ref.requires", { r: c.requires.join(", ") || "—", p: c.prerequisites.join(", ") || "—", c: c.concepts.join(", ") })}
          </p>
        </div>
        <div className="space-y-4 text-sm">
          <div>
            <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{t("ref.misc")}</h3>
            {miscs.length === 0 && <p className="text-xs text-slate-400">{t("ref.none")}</p>}
            {miscs.map((m) => (
              <p key={m.code}>
                <span className="me-1 font-mono text-xs text-slate-500">{m.code}</span>
                {m.label}
              </p>
            ))}
          </div>
          <div>
            <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{t("ref.interventions")}</h3>
            {intvs.length === 0 && <p className="text-xs text-slate-400">{t("ref.none")}</p>}
            {intvs.map((i) => (
              <p key={i.code}>
                <span className="me-1 font-mono text-xs text-slate-500">{i.code}</span>
                {i.label}
              </p>
            ))}
          </div>
          <div>
            <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{t("ref.assessment")}</h3>
            {c.assessment_items.length === 0 ? (
              <p className="text-xs text-amber-700">{t("ref.notAssessed")}</p>
            ) : (
              c.assessment_items.map((it) => (
                <p key={it.code} className="text-xs">
                  <span className="font-mono">{it.code}</span> ({t("ref.pts", { n: it.points })}) {it.statement}
                </p>
              ))
            )}
          </div>
        </div>
        <div className="space-y-3 text-sm">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">{t("ref.activities", { n: c.coverage.activities })}</h3>
          {c.coverage.discriminating === 0 && (
            <p className="rounded-md bg-amber-50 px-2 py-1 text-xs text-amber-800">{t("ref.noDiscriminating")}</p>
          )}
          {byRole.map(({ role, list }) =>
            list.length ? (
              <div key={role}>
                <p className="text-xs text-slate-500">{ROLE[role]}</p>
                <div className="mt-1 flex flex-wrap gap-1">
                  {list.map((a) => (
                    <Pill key={a.code} title={a.statement} cls={a.link === "main" ? undefined : "bg-white text-slate-500 ring-slate-200"}>
                      {a.code}
                    </Pill>
                  ))}
                </div>
              </div>
            ) : null,
          )}
        </div>
      </div>
    </Card>
  );
}
