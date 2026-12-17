// Annales hors connexion (lot S10, seconde partie). Les sujets publiés pour le niveau de l'élève sont gardés sur
// le téléphone ; l'entraînement et l'examen blanc se font sans réseau. Un nombre est vérifié tout de suite par
// empreinte salée (le téléphone ne connaît pas la réponse) ; le reste est vérifié par le serveur au retour du
// réseau. Chaque travail garde l'identifiant créé sur le téléphone : le renvoi ne crée pas de doublon.

import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { uuid } from "../lib/uuid";
import type { FigureReplayData } from "../figures/types";
import { lightHash, solvedKey } from "./light";
import { idb, offlineUser, userKey } from "./store";

export type Rung = {
  kind: "method" | "hint" | "solution"; text?: string; steps?: string[]; expected?: string | null; tips?: string[];
  criteria?: string[]; figure?: FigureReplayData | null;
};
export interface OfflineExamQuestion {
  id: string; number: string; exercise: string | null; statement: string; points: number | null;
  answer_kind: "value" | "expression" | "open"; skills: string[]; figure: FigureReplayData | null; rungs: Rung[];
  check: { salt: string; hash: string; mistakes: { hash: string; feedback: string | null }[] } | null;
}
export interface OfflineExamPaper {
  id: string; title: string; exam: string; subject: string; subject_label: string; year: number; session: string | null;
  duration_min: number; points: number; scale_max: number | null; scale: string; questions: OfflineExamQuestion[];
}
export interface ExamBundle {
  format: number; generated_at: string; pack: string;
  exams: { code: string; label: string; level: string }[]; papers: OfflineExamPaper[];
}
export type LocalResult = "correct" | "incorrect" | "unreadable" | "open" | "deferred";
export interface LocalWork { answer?: string; result?: LocalResult; feedback?: string | null; help?: number; self_points?: number }
export interface LocalAttempt {
  id: string; paper: string; mode: "practice" | "mock"; started_at: string; deadline: string | null;
  submitted_at: string | null; answers: Record<string, LocalWork>; dirty: boolean; synced_score?: number | null;
}

const EVENT = "neorys:offline";
const changed = () => window.dispatchEvent(new Event(EVENT));
const uidOrThrow = () => {
  const uid = offlineUser.get();
  if (!uid) throw new Error("no offline user");
  return uid;
};

export async function getExamBundle(uid = offlineUser.get()): Promise<ExamBundle | undefined> {
  return uid ? idb.get<ExamBundle>(userKey(uid, "exams")) : undefined;
}

export async function downloadExamBundle(): Promise<ExamBundle> {
  const uid = uidOrThrow();
  const b = await api<ExamBundle>("/api/exams/offline");
  await idb.set(userKey(uid, "exams"), b);
  if (b.papers.some((p) => p.questions.some((q) => q.figure)))
    await import("../figures/lazy").then((m) => m.preloadFigures()).catch(() => undefined);
  changed();
  return b;
}

export async function localAttempts(uid = offlineUser.get()): Promise<LocalAttempt[]> {
  if (!uid) return [];
  const keys = await idb.keys(userKey(uid, "exam-attempt", ""));
  const all = await Promise.all(keys.map((k) => idb.get<LocalAttempt>(k)));
  return all.filter((x): x is LocalAttempt => !!x).sort((a, b) => b.started_at.localeCompare(a.started_at));
}

export async function getLocalAttempt(id: string): Promise<LocalAttempt | undefined> {
  const uid = offlineUser.get();
  return uid ? idb.get<LocalAttempt>(userKey(uid, "exam-attempt", id)) : undefined;
}

async function save(a: LocalAttempt): Promise<LocalAttempt> {
  await idb.set(userKey(uidOrThrow(), "exam-attempt", a.id), a);
  changed();
  return a;
}

export async function startLocal(paper: OfflineExamPaper, mode: "practice" | "mock"): Promise<LocalAttempt> {
  if (mode === "practice") {
    const open = (await localAttempts()).find((a) => a.paper === paper.id && a.mode === "practice");
    if (open) return open;
  }
  const now = new Date();
  return save({
    id: uuid(), paper: paper.id, mode, started_at: now.toISOString(), submitted_at: null, answers: {}, dirty: true,
    deadline: mode === "mock" ? new Date(now.getTime() + paper.duration_min * 60000).toISOString() : null,
  });
}

/** Vérification sur le téléphone : seulement un nombre, par empreinte ; sinon « deferred » (au retour du réseau). */
export function localCheck(q: OfflineExamQuestion, answer: string): { result: LocalResult; feedback: string | null } {
  if (q.answer_kind === "open") return { result: "open", feedback: null };
  if (!q.check) return { result: "deferred", feedback: null };
  const key = solvedKey(answer.replace(/\s*[a-zA-Zµ°%€$²³]+\s*$/u, ""));
  if (!key) return { result: "deferred", feedback: null };
  const h = lightHash(q.check.salt, key);
  if (h === q.check.hash) return { result: "correct", feedback: null };
  const mk = q.check.mistakes.find((x) => x.hash === h);
  return { result: "incorrect", feedback: mk?.feedback ?? null };
}

export async function localAnswer(a: LocalAttempt, q: OfflineExamQuestion, answer: string) {
  if (a.submitted_at) throw new Error("submitted");
  const c = localCheck(q, answer);
  const w = { ...(a.answers[q.id] ?? {}), answer, ...c };
  await save({ ...a, answers: { ...a.answers, [q.id]: w }, dirty: true });
  return a.mode === "mock" ? { saved: true } : { saved: true, result: c.result, feedback: c.feedback };
}

export async function localHelp(a: LocalAttempt, q: OfflineExamQuestion) {
  const level = a.answers[q.id]?.help ?? 0;
  const total = q.rungs.length;
  if (level >= total) return { level, total, rung: q.rungs[total - 1], done: true };
  await save({ ...a, answers: { ...a.answers, [q.id]: { ...(a.answers[q.id] ?? {}), help: level + 1 } }, dirty: true });
  return { level: level + 1, total, rung: q.rungs[level], done: level + 1 === total };
}

export async function localSubmit(a: LocalAttempt) {
  if (a.submitted_at) return a;
  return save({ ...a, submitted_at: new Date().toISOString(), dirty: true });
}

export async function localSelf(a: LocalAttempt, q: OfflineExamQuestion, points: number) {
  const p = Math.max(0, Math.min(points, q.points ?? 0));
  return save({ ...a, answers: { ...a.answers, [q.id]: { ...(a.answers[q.id] ?? {}), self_points: p } }, dirty: true });
}

/** Note provisoire : réponses chiffrées vérifiées sur le téléphone, auto-évaluation des questions rédigées. */
export function localScore(a: LocalAttempt, p: OfflineExamPaper): { score: number; pending: number } {
  let score = 0;
  let pending = 0;
  for (const q of p.questions) {
    const w = a.answers[q.id] ?? {};
    if (q.answer_kind === "open") score += Math.min(q.points ?? 0, w.self_points ?? 0);
    else if (w.result === "correct") score += q.points ?? 0;
    else if (w.result === "deferred") pending += 1;
  }
  return { score: Math.round(score * 100) / 100, pending };
}

let flushing: Promise<number> | null = null;

/** Envoie les travaux faits sans réseau ; le serveur revérifie chaque réponse et renvoie son verdict. */
export function flushExams(): Promise<number> {
  if (flushing) return flushing;
  flushing = (async () => {
    const dirty = (await localAttempts()).filter((a) => a.dirty);
    if (!dirty.length) return 0;
    type Row = { id: string; status: string; score: number | null; results?: Record<string, { result: LocalResult; feedback: string | null }> };
    const out = await api<{ attempts: Row[] }>("/api/exams/offline/sync", {
      method: "POST",
      body: JSON.stringify({
        attempts: dirty.map((a) => ({
          id: a.id, paper: a.paper, mode: a.mode, deadline: a.deadline, submitted_at: a.submitted_at,
          answers: Object.fromEntries(Object.entries(a.answers).map(([k, w]) => [k, { answer: w.answer ?? null, help: w.help ?? 0, self_points: w.self_points ?? null }])),
        })),
      }),
    });
    for (const r of out.attempts) {
      const a = dirty.find((x) => x.id === r.id);
      if (!a) continue;
      const answers = { ...a.answers };
      for (const [k, v] of Object.entries(r.results ?? {})) answers[k] = { ...(answers[k] ?? {}), result: v.result, feedback: v.feedback };
      // Le travail a pu changer pendant l'envoi : il reste à envoyer s'il n'est plus le même.
      const now = await getLocalAttempt(a.id);
      const same = now && JSON.stringify(now.answers) === JSON.stringify(a.answers) && now.submitted_at === a.submitted_at;
      await save({ ...(now ?? a), answers: same ? answers : (now ?? a).answers, dirty: !same && r.status !== "rejected", synced_score: r.score });
    }
    return out.attempts.length;
  })().finally(() => {
    flushing = null;
  });
  return flushing;
}

export function useExamOffline() {
  const [s, setS] = useState<{ bundle: ExamBundle | null; attempts: LocalAttempt[] }>({ bundle: null, attempts: [] });
  useEffect(() => {
    let alive = true;
    const refresh = async () => {
      const [b, at] = await Promise.all([getExamBundle(), localAttempts()]);
      if (alive) setS({ bundle: b ?? null, attempts: at });
    };
    void refresh();
    for (const e of [EVENT, "online", "offline"]) window.addEventListener(e, refresh);
    return () => {
      alive = false;
      for (const e of [EVENT, "online", "offline"]) window.removeEventListener(e, refresh);
    };
  }, []);
  return s;
}
