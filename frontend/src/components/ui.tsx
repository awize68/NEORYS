import type { ReactNode } from "react";
import type { MasteryState, NumberLine, SessionRef } from "../lib/api";
import { t } from "../i18n";
import { DIAG_STATUS, MASTERY, VALIDATION } from "../lib/labels";

export function Card({ title, actions, children, className = "", id }: {
  id?: string;
  title?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section id={id} className={`scroll-mt-20 rounded-xl border border-slate-200 bg-white shadow-sm ${className}`}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-4 border-b border-slate-100 px-5 py-3">
          <h2 className="text-sm font-semibold text-slate-800">{title}</h2>
          {actions}
        </header>
      )}
      <div className="p-5">{children}</div>
    </section>
  );
}

export function Pill({ children, cls = "bg-slate-100 text-slate-700 ring-slate-200", title }: {
  children: ReactNode;
  cls?: string;
  title?: string;
}) {
  return (
    <span title={title} className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${cls}`}>
      {children}
    </span>
  );
}

export function MasteryPill({ state, onClick }: { state: MasteryState; onClick?: () => void }) {
  const m = MASTERY[state];
  const content = (
    <>
      <span className={`h-1.5 w-1.5 rounded-full ${m.dot}`} />
      {m.label}
    </>
  );
  if (onClick)
    return (
      <button type="button" onClick={onClick} className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset hover:brightness-95 ${m.cls}`}>
        {content}
      </button>
    );
  return <Pill cls={m.cls}>{content}</Pill>;
}

export function DiagPill({ status }: { status: string }) {
  const d = DIAG_STATUS[status] ?? { label: status, cls: "" };
  return <Pill cls={d.cls}>{d.label}</Pill>;
}

export function ValidationPill({ status, provenance }: { status: string; provenance?: string }) {
  const v = VALIDATION[status] ?? { label: status, cls: "" };
  const label = status === "proposed" && provenance === "ai" ? t("ui.proposedByAi") : v.label;
  return <Pill cls={v.cls}>{label}</Pill>;
}

export function Tag({ kind }: { kind: "rule" | "ai" | "teacher" }) {
  const map = {
    rule: [t("ui.tag.rule"), "bg-indigo-50 text-indigo-700 ring-indigo-200", t("ui.tag.ruleTitle")],
    ai: [t("ui.tag.ai"), "bg-fuchsia-50 text-fuchsia-700 ring-fuchsia-200", t("ui.tag.aiTitle")],
    teacher: [t("ui.tag.teacher"), "bg-teal-50 text-teal-700 ring-teal-200", t("ui.tag.teacherTitle")],
  } as const;
  const [label, cls, title] = map[kind];
  return (
    <Pill cls={cls} title={title}>
      {label}
    </Pill>
  );
}

export function SessionPicker({ sessions, value, onChange }: {
  sessions: SessionRef[];
  value: string | null;
  onChange: (code: string) => void;
}) {
  return (
    <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-sm">
      {sessions.map((s) => (
        <button
          key={s.code}
          type="button"
          onClick={() => onChange(s.code)}
          title={s.label}
          className={`rounded-md px-3 py-1 ${value === s.code ? "bg-brand-600 text-white" : "text-slate-600 hover:bg-slate-100"}`}
        >
          {t("ui.after", { session: s.label.split("—")[0].trim().replace("Séance", "séance") })}
        </button>
      ))}
    </div>
  );
}

export function Loading() {
  return <p className="p-8 text-sm text-slate-500">{t("common.loading")}</p>;
}

export function ErrorBox({ error }: { error: unknown }) {
  return (
    <p className="m-6 rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
      {error instanceof Error ? error.message : String(error)}
    </p>
  );
}

/** Représentation de la solution d'une inéquation sur une droite graduée (niveau 3e). */
export function NumberLineView({ nl, expected }: { nl: NumberLine; expected?: NumberLine | null }) {
  const w = 220;
  const cx = w / 2;
  const right = nl.side === "right";
  const color = expected && (expected.closed !== nl.closed || expected.side !== nl.side) ? "#e11d48" : "#2553e0";
  return (
    <svg width={w} height={44} viewBox={`0 0 ${w} 44`} role="img" aria-label={t("ui.numberLine", { bound: nl.bound, closed: t(nl.closed ? "ui.included" : "ui.excluded"), side: t(right ? "ui.right" : "ui.left") })}>
      <line x1={8} y1={22} x2={w - 8} y2={22} stroke="#94a3b8" strokeWidth={1.5} />
      <polygon points={`${w - 8},22 ${w - 14},18 ${w - 14},26`} fill="#94a3b8" />
      <line x1={right ? cx : 8} y1={22} x2={right ? w - 12 : cx} y2={22} stroke={color} strokeWidth={4} opacity={0.6} />
      {/* crochet : tourné vers les solutions si la borne est incluse, vers l'extérieur sinon */}
      {(() => {
        const towardSolutions = right ? 1 : -1;
        const dir = nl.closed ? towardSolutions : -towardSolutions;
        return (
          <path d={`M ${cx + 6 * dir} 12 L ${cx} 12 L ${cx} 32 L ${cx + 6 * dir} 32`} fill="none" stroke={color} strokeWidth={2.5} />
        );
      })()}
      <text x={cx} y={43} textAnchor="middle" fontSize={11} fill="#334155">
        {nl.bound}
      </text>
    </svg>
  );
}
