// File d'envoi et chapitre téléchargé (lot S5). Les réponses faites sans réseau attendent ici, chacune avec un
// identifiant créé sur le téléphone : le renvoi après une coupure ne crée pas de doublon côté serveur.

import { useEffect, useState } from "react";
import { api, type HintOut, type NumberLine } from "../lib/api";
import { uuid } from "../lib/uuid";
import type { PublicFigure } from "../figures/types";
import type { LightKit } from "./light";
import { idb, offlineUser, userKey } from "./store";

export type QueueKind = "events" | "hints" | "capsule_results";
interface QueueItem {
  kind: QueueKind;
  body: Record<string, unknown> & { id: string; occurred_at: string };
}

export interface OfflineActivity {
  code: string;
  title: string;
  statement: string;
  type: string;
  input_mode: string;
  has_number_line: boolean;
  has_context: boolean;
  check: LightKit | null;
  hints: Record<string, HintOut[]>;
  figure?: PublicFigure | null;
}

export interface OfflineBundle {
  format: number;
  generated_at: string;
  student: string;
  course: { code: string; label: string };
  pack: { code: string; version: string; title: string };
  engine: { id: string; version: string; light: string | null };
  activities: Record<string, OfflineActivity>;
  capsules: string[];
  prefetch: string[];
}

interface SyncResult {
  at: string;
  created: number;
  diverged: { id: string; correct: boolean | null }[];
  rejected: number;
}

const EVENT = "neorys:offline";
const changed = () => window.dispatchEvent(new Event(EVENT));

// ------------------------------------------------------------------ file d'envoi
export async function enqueue(kind: QueueKind, body: Record<string, unknown>): Promise<string> {
  const uid = offlineUser.get();
  if (!uid) throw new Error("no offline user");
  const id = (body.id as string | undefined) ?? uuid();
  const item: QueueItem = { kind, body: { ...body, id, occurred_at: new Date().toISOString() } };
  await idb.set(userKey(uid, "queue", id), item);
  changed();
  return id;
}

export async function pending(uid = offlineUser.get()): Promise<QueueItem[]> {
  if (!uid) return [];
  const keys = await idb.keys(userKey(uid, "queue", ""));
  const items = await Promise.all(keys.map((k) => idb.get<QueueItem>(k)));
  return items.filter((x): x is QueueItem => !!x);
}

let flushing: Promise<SyncResult | null> | null = null;

/** Envoie la file au serveur. Ce qui est reçu (créé, déjà reçu ou refusé) sort de la file ; le reste attend. */
export function flush(): Promise<SyncResult | null> {
  if (flushing) return flushing;
  flushing = (async () => {
    const uid = offlineUser.get();
    const items = await pending(uid);
    if (!uid || items.length === 0) return null;
    const body: Record<QueueKind, unknown[]> = { events: [], hints: [], capsule_results: [] };
    for (const it of items) body[it.kind].push(it.body);
    type Row = { id: string; status: string; correct?: boolean | null; diverged?: boolean };
    const out = await api<Record<QueueKind, Row[]>>("/api/offline/sync", { method: "POST", body: JSON.stringify(body) });
    const rows = [...out.events, ...out.hints, ...out.capsule_results];
    await Promise.all(rows.map((r) => idb.del(userKey(uid, "queue", r.id))));
    const result: SyncResult = {
      at: new Date().toISOString(),
      created: rows.filter((r) => r.status === "created").length,
      diverged: out.events.filter((r) => r.diverged).map((r) => ({ id: r.id, correct: r.correct ?? null })),
      rejected: rows.filter((r) => r.status === "rejected").length,
    };
    await idb.set(userKey(uid, "last-sync"), result);
    return result;
  })().finally(() => {
    flushing = null;
    changed();
  });
  return flushing;
}

/** Envoi automatique : au retour du réseau, au démarrage, et toutes les minutes tant que la file n'est pas vide. */
export function startAutoSync(): () => void {
  const tryFlush = () => {
    if (!navigator.onLine) return;
    void flush().catch(() => undefined);
    void import("./exams").then((m) => m.flushExams()).catch(() => undefined); // annales (S10)
  };
  window.addEventListener("online", tryFlush);
  const timer = setInterval(tryFlush, 60000);
  tryFlush();
  return () => {
    window.removeEventListener("online", tryFlush);
    clearInterval(timer);
  };
}

// ------------------------------------------------------------------ chapitre téléchargé
export async function getBundle(uid = offlineUser.get()): Promise<OfflineBundle | undefined> {
  return uid ? idb.get<OfflineBundle>(userKey(uid, "bundle")) : undefined;
}

/** Télécharge le chapitre et garde les pages dont l'élève aura besoin sans réseau. */
export async function downloadBundle(onProgress?: (done: number, total: number) => void): Promise<OfflineBundle> {
  const uid = offlineUser.get();
  if (!uid) throw new Error("no offline user");
  const b = await api<OfflineBundle>("/api/offline/bundle");
  await idb.set(userKey(uid, "bundle"), b);
  // Fenêtre « Figure » : charger JSXGraph une fois pour que le service worker le garde.
  if (Object.values(b.activities).some((a) => a.figure)) await import("../figures/lazy").then((m) => m.preloadFigures()).catch(() => undefined);
  let done = 0;
  for (const url of b.prefetch) {
    await api(url).catch(() => undefined); // api() garde chaque page lue (lib/api.ts)
    onProgress?.(++done, b.prefetch.length);
  }
  changed();
  return b;
}

// ------------------------------------------------------------------ état affiché
export interface OfflineStatus {
  online: boolean;
  pending: number;
  bundle: { at: string; title: string; size: number } | null;
  lastSync: SyncResult | null;
}

export function useOfflineStatus(): OfflineStatus {
  const [s, setS] = useState<OfflineStatus>({ online: navigator.onLine, pending: 0, bundle: null, lastSync: null });
  useEffect(() => {
    let alive = true;
    const refresh = async () => {
      const uid = offlineUser.get();
      const [items, b, last] = await Promise.all([
        pending(uid),
        getBundle(uid),
        uid ? idb.get<SyncResult>(userKey(uid, "last-sync")) : undefined,
      ]);
      if (alive)
        setS({
          online: navigator.onLine,
          pending: items.length,
          bundle: b ? { at: b.generated_at, title: b.pack.title, size: JSON.stringify(b).length } : null,
          lastSync: last ?? null,
        });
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

/** Hors connexion, l'indice suivant vient des échelles préparées par le serveur ; il est mis en file comme trace. */
export async function offlineHint(
  act: OfflineActivity,
  ladderKey: string,
  given: HintOut[],
  attempt: string,
  steps: string[],
): Promise<HintOut | null> {
  const ladder = act.hints[ladderKey] ?? act.hints.error ?? act.hints.stuck ?? [];
  const already = given.filter((h) => h.focus === (ladder[0]?.focus ?? null)).length;
  const h = ladder[Math.min(already, ladder.length - 1)];
  if (!h) return null;
  const exhausted = already >= ladder.length;
  const id = await enqueue("hints", {
    attempt_id: attempt, activity: act.code, level: h.level, situation: h.situation, focus: h.focus, ladder: h.ladder,
    misconception: h.misconception, competency: h.competency, line: h.line, text: h.text, steps,
  });
  return { ...h, id, exhausted, max_level: ladder.length };
}

export type { NumberLine };
