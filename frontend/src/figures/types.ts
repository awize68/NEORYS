// Formes échangées avec le serveur (app/figures/geometry.shape_out et read_student).

export type ShapeOut =
  | { id: string; label: string | null; kind: "point"; x: number; y: number }
  | { id: string; label: string | null; kind: "line" | "segment" | "ray"; p: [number, number]; q: [number, number] }
  | { id: string; label: string | null; kind: "circle"; c: [number, number]; r: number }
  | { id: string; label: string | null; kind: "polygon"; points: [number, number][] };

export interface BoardSpec {
  bbox: [number, number, number, number];
  grid: boolean;
  axis: boolean;
  snap: number;
}

/** Figure d'un exercice, telle que l'élève la reçoit : jamais la construction de référence. */
export interface PublicFigure {
  board: BoardSpec;
  tools: string[];
  given: ShapeOut[];
  answer_count: number;
}

/** Construction montrée pas à pas (indice de niveau 4, solution). */
export interface FigureReplayData {
  board: BoardSpec;
  given: ShapeOut[];
  steps: { say: string | null; object: ShapeOut }[];
}

export type StudentObject =
  | { kind: "point"; x: number; y: number }
  | { kind: "line" | "segment" | "ray"; p: [number, number]; q: [number, number] }
  | { kind: "circle"; c: [number, number]; r: number };

export interface StudentFigure {
  objects: StudentObject[];
  /** Outils utilisés, dans l'ordre (pour l'enseignant). */
  log: string[];
}
