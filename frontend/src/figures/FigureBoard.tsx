// Fenêtre « Figure » : plateau JSXGraph avec les instruments (règle, équerre, compas). Chargée à la demande
// (figures/lazy.tsx) : les exercices sans figure ne téléchargent pas JSXGraph.

import JXG from "jsxgraph";
import { useEffect, useId, useRef, useState } from "react";
import { t } from "../i18n";
import type { BoardSpec, FigureReplayData, PublicFigure, ShapeOut, StudentFigure, StudentObject } from "./types";

type El = JXG.GeometryElement & Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
type Board = JXG.Board;

const GIVEN = { strokeColor: "#0f172a", fillColor: "#0f172a", fixed: true, highlight: false };
const MINE = { strokeColor: "#2553e0", fillColor: "#2553e0" };
const STEP = { strokeColor: "#64748b", fillColor: "#64748b", dash: 0 };
const LAST = { strokeColor: "#d97706", fillColor: "#d97706", strokeWidth: 3 };

function initBoard(container: string, b: BoardSpec): Board {
  JXG.Options.text.fontSize = 14;
  return JXG.JSXGraph.initBoard(container, {
    boundingbox: b.bbox,
    axis: b.axis,
    grid: b.grid,
    keepAspectRatio: true,
    showCopyright: false,
    showNavigation: false,
    pan: { enabled: false },
    zoom: { enabled: false },
  } as never);
}

/** Dessine une forme calculée par le serveur (objet donné, ou étape d'une construction montrée). */
function draw(board: Board, s: ShapeOut, style: object): El {
  const label = s.label ?? "";
  if (s.kind === "point") {
    return board.create("point", [s.x, s.y], { ...style, name: label, size: 3, fixed: true, withLabel: !!label }) as El;
  }
  if (s.kind === "circle") {
    return board.create("circle", [s.c, s.r], { ...style, fixed: true, fillOpacity: 0, strokeWidth: 1.5 }) as El;
  }
  if (s.kind === "polygon") {
    return board.create("polygon", s.points, { ...style, fixed: true, fillOpacity: 0.1, vertices: { visible: false } }) as El;
  }
  const ends = [s.p, s.q];
  const opts = { ...style, fixed: true, name: label, withLabel: !!label, strokeWidth: 2 };
  if (s.kind === "segment") return board.create("segment", ends, opts) as El;
  return board.create("line", ends, { ...opts, straightFirst: s.kind === "line", straightLast: true }) as El;
}

// Classes d'objets de JSXGraph (JXG.OBJECT_CLASS_POINT, _LINE, _CIRCLE ; absentes des types fournis).
const CLASS_POINT = 1, CLASS_LINE = 2, CLASS_CIRCLE = 3;
const isPoint = (e: El) => e.elementClass === CLASS_POINT;
const isStraight = (e: El) => e.elementClass === CLASS_LINE;
const isCircle = (e: El) => e.elementClass === CLASS_CIRCLE;
const isCurve = (e: El) => isStraight(e) || isCircle(e);

const TOOL_LABEL: Record<string, string> = {
  point: "fig.tool.point",
  segment: "fig.tool.segment",
  line: "fig.tool.line",
  ray: "fig.tool.ray",
  circle: "fig.tool.circle",
  compass: "fig.tool.compass",
  perpendicular: "fig.tool.perpendicular",
  parallel: "fig.tool.parallel",
  midpoint: "fig.tool.midpoint",
  intersection: "fig.tool.intersection",
  delete: "fig.tool.delete",
};
/** Ce qu'il faut sélectionner, dans l'ordre, pour chaque instrument. */
const NEEDS: Record<string, ("point" | "straight" | "curve")[]> = {
  point: [],
  segment: ["point", "point"],
  line: ["point", "point"],
  ray: ["point", "point"],
  circle: ["point", "point"],
  compass: ["point", "point", "point"],
  perpendicular: ["straight", "point"],
  parallel: ["straight", "point"],
  midpoint: ["point", "point"],
  intersection: ["curve", "curve"],
};

function serialize(board: Board, mine: El[]): StudentObject[] {
  const out: StudentObject[] = [];
  for (const e of mine) {
    if (!board.objects[e.id as string]) continue;
    if (isPoint(e)) {
      if (Number.isFinite(e.X()) && Number.isFinite(e.Y())) out.push({ kind: "point", x: e.X(), y: e.Y() });
    } else if (isStraight(e)) {
      const p: [number, number] = [e.point1.X(), e.point1.Y()];
      const q: [number, number] = [e.point2.X(), e.point2.Y()];
      const sf = e.evalVisProp ? e.evalVisProp("straightfirst") : e.visProp.straightfirst;
      const sl = e.evalVisProp ? e.evalVisProp("straightlast") : e.visProp.straightlast;
      out.push({ kind: !sf && !sl ? "segment" : !sf ? "ray" : "line", p, q });
    } else if (isCircle(e)) {
      out.push({ kind: "circle", c: [e.center.X(), e.center.Y()], r: e.Radius() });
    }
  }
  return out;
}

export function FigureBoard({ figure, onChange, readOnly = false }: { figure: PublicFigure; onChange: (f: StudentFigure) => void; readOnly?: boolean }) {
  const id = "fig" + useId().replace(/[^a-zA-Z0-9]/g, "");
  const [tool, setTool] = useState<string>(figure.tools.includes("point") ? "point" : figure.tools[0]);
  const [picked, setPicked] = useState(0);
  const st = useRef<{ board: Board | null; mine: El[]; pending: El[]; log: string[]; tool: string; letters: string[] }>({
    board: null, mine: [], pending: [], log: [], tool, letters: [],
  });
  st.current.tool = tool;
  const emit = useRef(onChange);
  emit.current = onChange;

  useEffect(() => {
    const s = st.current;
    const board = initBoard(id, figure.board);
    s.board = board;
    s.mine = [];
    s.pending = [];
    s.log = [];
    const used = new Set(figure.given.map((g) => g.label ?? g.id));
    s.letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("").filter((l) => !used.has(l));
    for (const g of figure.given) draw(board, g, GIVEN);

    let timer: ReturnType<typeof setTimeout> | undefined;
    const changed = () => {
      clearTimeout(timer);
      timer = setTimeout(() => emit.current({ objects: serialize(board, s.mine), log: [...s.log] }), 250);
    };
    const nextName = () => s.letters.shift() ?? "";
    const add = (e: El, logTool: string) => {
      s.mine.push(e);
      s.log.push(logTool);
      changed();
      return e;
    };
    const under = (evt: unknown) => board.getAllObjectsUnderMouse(evt) as El[];
    const snap = (v: number) => (figure.board.snap > 0 ? Math.round(v / figure.board.snap) * figure.board.snap : v);

    // Un point : existant sous le doigt, sinon à l'intersection de deux tracés, sinon sur un tracé, sinon libre.
    const pointAt = (evt: unknown): El => {
      const objs = under(evt);
      const p = objs.find(isPoint);
      if (p) return p;
      const [x, y] = board.getUsrCoordsOfMouse(evt);
      const curves = objs.filter(isCurve);
      if (curves.length >= 2) return intersectionNear(curves[0], curves[1], x, y, "point");
      const style = { ...MINE, name: nextName(), size: 3 };
      if (curves.length === 1) return add(board.create("glider", [x, y, curves[0]], style) as El, "point");
      return add(board.create("point", [snap(x), snap(y)], { ...style, snapToGrid: figure.board.snap > 0, snapSizeX: figure.board.snap, snapSizeY: figure.board.snap }) as El, "point");
    };
    const intersectionNear = (a: El, b: El, x: number, y: number, logTool: string): El => {
      const style = { ...MINE, name: nextName(), size: 3 };
      let p = board.create("intersection", [a, b, 0], style) as El;
      if (!isStraight(a) || !isStraight(b)) {
        const q = board.create("intersection", [a, b, 1], { visible: false }) as El;
        const d = (e: El) => Math.hypot(e.X() - x, e.Y() - y);
        if (d(q) < d(p)) {
          board.removeObject(p);
          p = board.create("intersection", [a, b, 1], style) as El;
        }
        board.removeObject(q);
      }
      return add(p, logTool);
    };

    board.on("down", (evt: unknown) => {
      if (readOnly) return;
      const tl = s.tool;
      const [x, y] = board.getUsrCoordsOfMouse(evt);
      if (tl === "delete") {
        const target = under(evt).find((e) => s.mine.includes(e));
        if (target) {
          board.removeObject(target);
          s.log.push("delete");
          changed();
        }
        return;
      }
      if (tl === "point") {
        pointAt(evt);
        return;
      }
      const need = NEEDS[tl] ?? [];
      const kind = need[s.pending.length];
      let el: El | undefined;
      if (kind === "point") el = pointAt(evt);
      else if (kind === "straight") el = under(evt).find(isStraight);
      else if (kind === "curve") el = under(evt).find((e) => isCurve(e) && !s.pending.includes(e));
      if (!el) return;
      el.setAttribute({ highlight: true });
      s.pending.push(el);
      setPicked(s.pending.length);
      if (s.pending.length < need.length) return;
      const [a, b, c] = s.pending;
      s.pending = [];
      setPicked(0);
      const line = { ...MINE, strokeWidth: 2 };
      if (tl === "segment") add(board.create("segment", [a, b], line) as El, tl);
      else if (tl === "line") add(board.create("line", [a, b], line) as El, tl);
      else if (tl === "ray") add(board.create("line", [a, b], { ...line, straightFirst: false }) as El, tl);
      else if (tl === "circle") add(board.create("circle", [a, b], { ...MINE, strokeWidth: 1.5, fillOpacity: 0 }) as El, tl);
      else if (tl === "compass") add(board.create("circle", [a, () => b.Dist(c)], { ...MINE, strokeWidth: 1.5, fillOpacity: 0 }) as El, tl);
      else if (tl === "perpendicular") add(board.create("perpendicular", [a, b], { ...line, point: { visible: false } }) as El, tl);
      else if (tl === "parallel") add(board.create("parallel", [a, b], { ...line, point: { visible: false } }) as El, tl);
      else if (tl === "midpoint") add(board.create("midpoint", [a, b], { ...MINE, name: nextName(), size: 3 }) as El, tl);
      else if (tl === "intersection") intersectionNear(a, b, x, y, tl);
    });
    board.on("update", changed);
    return () => {
      clearTimeout(timer);
      JXG.JSXGraph.freeBoard(board);
      s.board = null;
    };
    // La figure de l'exercice ne change pas pendant un essai (clé de composant = exercice + essai).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const undo = () => {
    const s = st.current;
    const last = [...s.mine].reverse().find((e) => s.board?.objects[e.id as string]);
    if (s.board && last) {
      s.board.removeObject(last);
      s.log.push("undo");
      emit.current({ objects: serialize(s.board, s.mine), log: [...s.log] });
    }
  };
  const choose = (x: string) => {
    for (const e of st.current.pending) e.setAttribute({ highlight: false });
    st.current.pending = [];
    setPicked(0);
    setTool(x);
  };
  const need = NEEDS[tool] ?? [];
  return (
    <div className="space-y-2">
      {!readOnly && (
        <div role="toolbar" aria-label={t("fig.tools")} className="flex flex-wrap gap-1">
          {figure.tools.map((x) => (
            <button key={x} type="button" aria-pressed={tool === x} onClick={() => choose(x)}
              className={`rounded-md border px-2.5 py-1 text-xs ${tool === x ? "border-brand-600 bg-brand-600 text-white" : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"}`}>
              {t(TOOL_LABEL[x] ?? x)}
            </button>
          ))}
          <button type="button" onClick={undo} className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs text-slate-700 hover:bg-slate-50">
            ↶ {t("fig.undo")}
          </button>
        </div>
      )}
      <div id={id} dir="ltr" className="aspect-[12/10] w-full touch-none rounded-md border border-slate-300 bg-white" />
      {!readOnly && <p className="text-xs text-slate-500">{t(`fig.howto.${tool}`)}{need.length > 1 ? ` (${picked}/${need.length})` : ""}</p>}
    </div>
  );
}

/** Construction montrée pas à pas : objets donnés, puis une étape à la fois avec sa phrase. */
export function FigureReplay({ data }: { data: FigureReplayData }) {
  const id = "rep" + useId().replace(/[^a-zA-Z0-9]/g, "");
  const [n, setN] = useState(1);
  const total = data.steps.length;
  // Même figure redonnée par un nouvel objet (page recalculée) : on garde le plateau, sans le recréer.
  const sig = JSON.stringify(data);
  useEffect(() => {
    const d = JSON.parse(sig) as FigureReplayData;
    const board = initBoard(id, d.board);
    for (const g of d.given) draw(board, g, GIVEN);
    d.steps.slice(0, n).forEach((s, i) => draw(board, s.object, i === n - 1 ? LAST : STEP));
    return () => JXG.JSXGraph.freeBoard(board);
  }, [id, sig, n]);
  return (
    <div className="space-y-2">
      <div id={id} dir="ltr" className="aspect-[12/10] w-full rounded-md border border-slate-200 bg-white" />
      <ol className="space-y-1 text-sm">
        {data.steps.slice(0, n).map((s, i) => s.say && (
          <li key={i} className={i === n - 1 ? "font-medium text-amber-800" : "text-slate-600"}>{i + 1}. {s.say}</li>
        ))}
      </ol>
      {total > 0 && <div className="flex flex-wrap gap-2">
        <button type="button" disabled={n <= 1} onClick={() => setN(n - 1)} className="rounded-md border border-slate-300 px-3 py-1 text-xs disabled:opacity-40">{t("fig.prevStep")}</button>
        <button type="button" disabled={n >= total} onClick={() => setN(n + 1)} className="rounded-md bg-brand-600 px-3 py-1 text-xs font-medium text-white disabled:opacity-40">{t("fig.nextStep")}</button>
        <span className="self-center text-xs text-slate-500">{t("fig.stepOf", { n, total })}</span>
      </div>}
    </div>
  );
}
