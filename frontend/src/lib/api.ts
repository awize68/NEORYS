// Client HTTP minimal de l'API NEORYS. Le jeton est conservé dans le stockage local du navigateur.
import { getLocale, t } from "../i18n";
import type { FigureReplayData, PublicFigure } from "../figures/types";
import { idb, offlineUser, userKey } from "../offline/store";

const TOKEN_KEY = "neorys.token";
const LOGOUT_KEY = "neorys.logout";

/** Après une connexion par l'ENT : adresse de déconnexion de Keycloak (ferme aussi la session ENT, indispensable
 * sur un poste partagé de la salle informatique). */
export const ssoLogoutStore = {
  get: () => localStorage.getItem(LOGOUT_KEY),
  set: (u: string) => localStorage.setItem(LOGOUT_KEY, u),
  clear: () => localStorage.removeItem(LOGOUT_KEY),
};

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

/** Pas de réseau (ou serveur injoignable) : statut 0. Les pages déjà lues restent disponibles (voir `api`). */
export const isOffline = (e: unknown) => e instanceof ApiError && e.status === 0;

// Hors connexion (lot S5) : chaque page lue par un élève est gardée sur le téléphone ; sans réseau, on la relit.
// Rien n'est gardé pour un enseignant ni pour les écrans de connexion.
const NOT_KEPT = /^\/api\/(auth\/(login|oidc|demo)|offline\/)/;
const keepKey = (uid: string, path: string) => userKey(uid, "get", path);

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = tokenStore.get();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  // Les textes produits par le serveur (tuteur, conseils, messages) suivent la langue choisie.
  if (!headers.has("Accept-Language")) headers.set("Accept-Language", getLocale());
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type"))
    headers.set("Content-Type", "application/json");
  const isGet = !init.method || init.method === "GET";
  const uid = offlineUser.get();
  const kept = isGet && !!uid && !NOT_KEPT.test(path);
  let res: Response;
  try {
    res = await fetch(path, { ...init, headers });
  } catch {
    if (kept) {
      const copy = await idb.get<T>(keepKey(uid!, path));
      if (copy !== undefined) return copy;
    }
    throw new ApiError(0, t(isGet ? "offline.pageUnavailable" : "offline.needsNetwork"));
  }
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = await res.json();
      msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      /* corps non JSON */
    }
    if (res.status === 401) tokenStore.clear();
    // Passerelle joignable mais API injoignable derrière (proxy) : traité comme une coupure.
    const down = res.status === 502 || res.status === 504;
    if (down && kept) {
      const copy = await idb.get<T>(keepKey(uid!, path));
      if (copy !== undefined) return copy;
    }
    throw new ApiError(down ? 0 : res.status, down ? t(isGet ? "offline.pageUnavailable" : "offline.needsNetwork") : msg);
  }
  const data = (await res.json()) as T;
  if (isGet && path === "/api/auth/me") rememberOfflineUser(data as unknown as Me);
  else if (kept) void idb.set(keepKey(uid!, path), data).catch(() => undefined);
  return data;
}

/** Seul un élève garde des données hors connexion sur l'appareil. */
export function rememberOfflineUser(me: Me | null) {
  offlineUser.set(me?.role === "student" ? me.id : null);
  if (me?.role === "student") void idb.set(keepKey(me.id, "/api/auth/me"), me).catch(() => undefined);
}

// ---------------------------------------------------------------- types
export type Role = "admin" | "teacher" | "student" | "parent";
export type MasteryState = "not_observed" | "fragile" | "in_progress" | "mastered";

export interface Me {
  id: string;
  code: string | null;
  role: Role;
  display_name: string;
  pseudonym: string | null;
  username: string;
  institution?: string | null;
  courses: { code: string; label: string }[];
  /** Langue d'interface retenue et langues proposées par l'établissement. */
  locale: string;
  locales: string[];
}

export interface SessionRef {
  code: string;
  label: string;
  date: string | null;
}

export interface CompetencyRef {
  code: string;
  label: string;
}

export interface Decision {
  id: string;
  student_id?: string;
  student?: string;
  misconception: string | null;
  misconception_label?: string | null;
  confidence?: string | null;
  action: string;
  intervention: string | null;
  intervention_label: string | null;
  activity: string | null;
  activity_label?: string | null;
  activity_statement?: string | null;
  rationale: string | null;
  rule: string | null;
  status: string;
  outcome: string | null;
  session: string | null;
}

export interface Dashboard {
  course: { code: string; label: string };
  pack: { code: string; version: string; title: string };
  sessions: SessionRef[];
  session: string | null;
  competencies: CompetencyRef[];
  students: {
    id: string;
    code: string;
    name: string;
    pseudonym: string | null;
    mastery: Record<string, MasteryState>;
    diagnostics: { misconception: string; label: string; status: string; confidence: string }[];
    needs_attention: boolean;
    attention_reasons: string[];
  }[];
  distribution: Record<string, Partial<Record<MasteryState, number>>>;
  class_misconceptions: { code: string; label: string; students: string[]; occurrences: number }[];
  decisions: Decision[];
  alerts: { competency: string; kind: string; message: string }[];
}

export interface Analysis {
  correct: boolean;
  core_correct: boolean;
  with_steps: boolean;
  rupture_line: number | null;
  line_results: boolean[] | null;
  line_solutions?: string[];
  misconception: string | null;
  misconception_label?: string | null;
  detector: string | null;
  expected_solution?: string | null;
  student_solution?: string | null;
  message?: string | null;
  engine?: string;
}

export interface NumberLine {
  bound: string;
  closed: boolean;
  side: "left" | "right";
}

export interface TraceEvent {
  id: string;
  code: string | null;
  session: string | null;
  occurred_at: string;
  activity: { code: string; title: string; statement: string; role: string; type: string };
  input_mode: string;
  steps: string[] | null;
  final_answer: string | null;
  number_line: NumberLine | null;
  context_answer: number | null;
  boolean_answer: boolean | null;
  form_answer: Record<string, string> | null;
  via_recommendation: string | null;
  analysis: Analysis | null;
  evidence: { competency: string; polarity: number; weight: number; kind: string; hint_level?: number }[];
  hints: HintTrace[];
  hint_level: number;
}

// ---------------------------------------------------------------- tuteur : indices progressifs
export interface HintTrace {
  id: string;
  attempt: string;
  activity: string | null;
  session: string | null;
  at: string;
  level: number;
  level_label: string;
  situation: string;
  misconception: string | null;
  competency: string | null;
  line: number | null;
  text: string;
  rephrased: boolean;
  steps: string[];
  reason?: string | null;
  twin?: string | null;
}

export interface SolutionState {
  available: boolean;
  reason: string | null;
  shown: boolean;
}

export interface SolutionOut {
  solution: {
    statement: string;
    lines: { text: string; comment: string | null }[];
    solution: string | null;
    number_line: NumberLine | null;
    context_answer: number | null;
    check: WorkedExampleOut["check"];
    figure?: FigureReplayData | null;
    verified_by: string;
  };
  twin: { code: string; title: string; statement: string } | null;
  attempt: { count: number; max_level: number; factor: number; assisted: boolean; solution_shown: boolean };
  message: string;
}

export interface CounterCheck {
  value: string;
  lines: { text: string; left: string; op: string; right: string; holds: boolean }[];
}

/** Passage du cours validé qui traite la difficulté visée par un indice (recherche « RAG »). */
export interface CourseSource {
  resource: string;
  resource_title: string;
  anchor: string;
  title: string;
  text: string;
  score: number;
  found_by: "link" | "vector";
  via: string[];
}

/** Exercice suivant conseillé (recommandation déterministe, app/core/recommender.py). */
export interface NextActivity {
  kind: "remediation" | "prerequisite" | "capsule" | "confidence" | "progress" | "teacher" | "done";
  activity: string | null;
  title: string | null;
  statement: string | null;
  why: string;
  competency?: string | null;
  misconception?: string | null;
  rule?: string;
  rationale?: string;
  alternatives?: string[] | null;
  prerequisite?: string | null;
  /** Capsule interactive proposée (kind « capsule ») : `activity` est alors vide. */
  capsule?: string | null;
}

/** Capsule interactive : résumé pour l'enseignant (liste, file « À valider »). */
export interface CapsuleSummary {
  id: string;
  code: string;
  title: string;
  status: "proposed" | "validated" | "rejected";
  origin: "ai" | "pack";
  guard: string | null;
  target: { kind: "prerequisite" | "misconception"; code: string; label: string; level: string | null };
  objective: string | null;
  activities: string[];
  questions: number;
  students: number;
}

/** Brique d'une capsule, lue par le lecteur (public/capsules/lecteur.html). */
export type Brique = Record<string, unknown>;

/** Réponse de l'orchestrateur à une question libre (POST /api/tutor/ask). */
export interface AskReply {
  intent: string;
  method: string;
  text: string;
  hint: HintOut | null;
  sources: CourseSource[];
  next: NextActivity | null;
}

export interface HintOut {
  id: string | null;
  level: number;
  level_label: string;
  kind: "nudge" | "locate" | "rule" | "example" | "message";
  situation: string;
  text: string;
  ladder: string | null;
  focus: string | null;
  misconception: string | null;
  competency: string | null;
  line: number | null;
  max_level: number;
  exhausted: boolean;
  details: {
    counter_check?: CounterCheck;
    move?: string;
    method?: { code: string; label: string; pack?: string; course?: string };
    example?: WorkedExampleOut | null;
    sources?: CourseSource[];
  };
  attempt?: { count: number; max_level: number; factor: number; assisted: boolean; solution_shown?: boolean };
  solution?: SolutionState;
}

export interface LineCheck {
  lines: { text: string; status: "ok" | "wrong" | "unchecked" | "unreadable" }[];
  situation: string;
  solved: boolean;
  correct: boolean;
  message: string;
  hint_available: boolean;
  progress: { ok: number; total: number; text: string };
  wrong_line: number | null;
  solution?: SolutionState;
  engine: string;
}

export interface HintSummary {
  total: number;
  by_level: Record<string, number>;
  solutions_shown: number;
  by_focus: { code: string; kind: string; label: string; count: number; max_level: number; attempts: number }[];
  unsubmitted: HintTrace[];
  policy: { positive_factor: Record<string, number>; not_strong_from_level: number };
}

export interface DiagnosticOut {
  id: string;
  misconception: string | null;
  label: string | null;
  description: string | null;
  likely_cause: string | null;
  competencies: string[];
  status: string;
  confidence: string;
  provenance: string;
  opened_in: string | null;
  transitions: { from: string | null; to: string; session: string | null; event: string | null; rule: string | null }[];
  supports: string[];
  contradicts: string[];
}

export interface MasteryRow {
  session?: string | null;
  state: MasteryState;
  positive_weight: number;
  evidence_count: number;
  explanation: string | null;
}

export interface StudentProfile {
  student: { id: string; code: string | null; name: string; pseudonym: string | null };
  course: { code: string; label: string };
  sessions: SessionRef[];
  session: string | null;
  competencies: CompetencyRef[];
  mastery: Record<string, MasteryRow>;
  history: Record<string, MasteryRow[]>;
  diagnostics: DiagnosticOut[];
  recommendations: Decision[];
  events: TraceEvent[];
  hints: HintSummary;
}

export interface WhyOut {
  competency: CompetencyRef;
  state: MasteryState;
  explanation: string;
  policy: { version: number; window: number; weights: Record<string, number> };
  evidence: {
    event: string | null;
    session: string | null;
    activity: string;
    kind: string;
    polarity: number;
    weight: number;
    misconception: string | null;
    in_window: boolean;
  }[];
}

export interface ReferentialCompetency {
  code: string;
  label: string;
  description: string;
  criteria: string[];
  requires: string[];
  prerequisites: string[];
  concepts: string[];
  depth: number;
  misconceptions: string[];
  interventions: string[];
  activities: { code: string; title: string; statement: string; role: string; link: string; discriminates: string[] }[];
  assessment_items: { code: string; statement: string; points: number | null }[];
  coverage: { activities: number; discriminating: number; verification: number; assessed: boolean };
  validation_status: string;
  provenance_type: string;
  provenance_ref: string | null;
  version: number;
}

export interface Referential {
  pack: { code: string; version: string; title: string; level: Record<string, string>; domain_engine: string };
  competencies: ReferentialCompetency[];
  concepts: { code: string; label: string; definition: string }[];
  prerequisites: { code: string; label: string; description: string; indicators: string[] }[];
  misconceptions: {
    code: string;
    label: string;
    description: string;
    likely_cause: string;
    competencies: string[];
    detectors: { type: string; mutation?: string; rule?: string }[];
    interventions: string[];
    discriminated_by: string[];
    validation_status: string;
  }[];
  interventions: {
    code: string;
    label: string;
    kind: string;
    targets: string[];
    explanation: string;
    activities: string[];
    verification: string[];
    priority: number;
  }[];
}

export interface PreviewOut {
  activity: { code: string; statement: string; type: string; role: string };
  engine: string;
  analysis: Analysis & { line_solutions: string[]; unreadable_line: number | null };
  misconception: {
    code: string;
    label: string;
    description: string;
    likely_cause: string;
    interventions: { code: string; label: string }[];
  } | null;
  evidence: { competency: string; polarity: number; weight: number; kind: string }[];
}

export interface SandboxActivity {
  /** Fenêtre « Figure » prévue par l'enseignant (exercice de construction ou figure d'appui). */
  figure?: PublicFigure | null;
  code: string;
  title: string;
  statement: string;
  type: string;
  role: string;
  relation: string;
  worked_solution: string[];
  has_number_line: boolean;
  has_context: boolean;
}

// ---------------------------------------------------------------- module 2 : ressources
export type ResourceStatus = "pending" | "extracting" | "extracted" | "validated" | "failed";

export interface ExtractionRunOut {
  id: string;
  status: "running" | "succeeded" | "failed";
  provider: string;
  model: string | null;
  prompt: string;
  items: number;
  error: string | null;
  started_at: string;
  finished_at: string | null;
  llm_call: string | null;
  strategy: "single" | "focused";
  steps_done: number;
  steps_total: number;
}

export interface ResourceOut {
  id: string;
  code: string;
  title: string;
  filename: string | null;
  mime_type: string;
  version: number;
  lineage_id: string;
  size_bytes: number | null;
  student_visible?: boolean;
  uploaded_at: string;
  status: ResourceStatus;
  error: string | null;
  items: Partial<Record<"proposed" | "validated" | "to_review" | "rejected", number>>;
  last_run: ExtractionRunOut | null;
  /** Classes servies par ce document (déposé une fois, partagé sans copie). */
  classes?: { code: string; label: string }[];
}

export interface ResourceList {
  course: { code: string; label: string };
  /** Classes de la progression de l'enseignant (même niveau, même matière). */
  classes?: { code: string; label: string }[];
  llm: { provider: string; model: string | null; local: boolean };
  resources: ResourceOut[];
}

export type ExtractionKind =
  | "concept"
  | "definition"
  | "competency"
  | "objective"
  | "prerequisite"
  | "misconception"
  | "method"
  | "example"
  | "exercise";

export interface ExtractedItemOut {
  id: string;
  order: number;
  kind: ExtractionKind;
  label: string;
  content: string;
  rationale: string;
  status: "proposed" | "validated" | "to_review" | "rejected";
  edited: boolean;
  original: { label: string; content: string; kind: string } | null;
  provenance_type: "ai";
  source: { anchor: string | null; quote: string | null; start: number | null; end: number | null; sourced: boolean };
  match: { code: string; method: "ai" | "lexical" | "teacher" | null; score: number | null; label: string | null; status: string | null } | null;
  target_table: string | null;
  merged: { table: string | null; code: string | null } | null;
  decided_at: string | null;
}

export interface ResourceDetail {
  resource: ResourceOut;
  versions: { id: string; version: number; uploaded_at: string; status: ResourceStatus }[];
  chunks: { anchor: string; kind: string; text: string; locator: Record<string, unknown> | null }[];
  runs: ExtractionRunOut[];
  current_run: string | null;
  items: ExtractedItemOut[];
  catalog: { code: string; table: string; label: string; status: string }[];
  prompt: { id: string; version: number };
}

// --------------------------------------------------------------------------- espace élève
export interface ProgressCompetency {
  code: string;
  label: string;
  teacher_label: string;
  state: MasteryState;
  state_label: string;
  trend: "up" | "down" | "same" | null;
  message: string;
  history: { session: string; state: MasteryState; label: string }[];
  progressed_since: string | null;
}

export interface ChapterProgress {
  course: { code: string; label: string };
  chapter: { code: string; title: string; level: string | null };
  sessions: SessionRef[];
  counts: Record<MasteryState, number>;
  headline: string;
  competencies: ProgressCompetency[];
}

export interface StudentProgress {
  student: { name: string };
  chapters: ChapterProgress[];
}

export interface WorkedExampleOut {
  title: string;
  statement: string;
  lines: { text: string; comment: string | null }[];
  solution: string | null;
  number_line: NumberLine | null;
  conclusion: string | null;
  /** Construction montrée pas à pas (exemple semblable d'un exercice de construction). */
  figure?: FigureReplayData | null;
  check: {
    kind: "substitution" | "test_value";
    value: string;
    left: string;
    left_value: string;
    right: string;
    right_value: string;
    op: string;
    solution: string;
  } | null;
  verified_by: string;
}

export interface MethodOut {
  code: string;
  label: string;
  summary: string;
  steps: string[];
  tips: { text: string; for_you: boolean; overcome: boolean }[];
  examples: WorkedExampleOut[];
  competencies: { code: string; label: string; state: MasteryState }[];
  for_you: boolean;
  source: string | null;
}

export interface ChapterSummary {
  course: { code: string; label: string };
  chapter: { code: string; title: string; level: string | null };
  objectives: { code: string; label: string; state: MasteryState; state_label: string }[];
  essentials: { code: string; label: string; points: string[]; source: string | null }[];
  vocabulary: { label: string; definition: string }[];
  focus: { text: string; method: string }[];
  methods: MethodOut[];
}
