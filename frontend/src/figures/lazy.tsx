import { lazy, Suspense } from "react";
import { Loading } from "../components/ui";
import type { FigureReplayData, PublicFigure, StudentFigure } from "./types";

const Board = lazy(() => import("./FigureBoard").then((m) => ({ default: m.FigureBoard })));
const Replay = lazy(() => import("./FigureBoard").then((m) => ({ default: m.FigureReplay })));

/** Charge JSXGraph seulement quand un exercice a une figure. */
export function LazyFigureBoard(props: { figure: PublicFigure; onChange: (f: StudentFigure) => void }) {
  return (
    <Suspense fallback={<Loading />}>
      <Board {...props} />
    </Suspense>
  );
}

export function LazyFigureReplay({ data }: { data: FigureReplayData }) {
  return (
    <Suspense fallback={<Loading />}>
      <Replay data={data} />
    </Suspense>
  );
}

/** À appeler pendant le téléchargement hors connexion : le service worker garde alors JSXGraph. */
export const preloadFigures = () => import("./FigureBoard").then(() => undefined);
