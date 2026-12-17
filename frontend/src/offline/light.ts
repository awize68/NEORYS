// Moteur léger (lot S5, décision D27) : corrige hors connexion la RÉPONSE FINALE d'une équation ou d'une
// inéquation du premier degré, à partir du kit préparé par le serveur (backend : light_kit du moteur de domaine).
// La réponse est ramenée à une forme canonique (« eq:5/1 », « gt:-3/1 »...) dont on compare l'empreinte salée à
// celles du kit : le téléphone ne connaît jamais la réponse attendue en clair. Les lignes intermédiaires ne sont pas
// vérifiées : le serveur rejoue l'analyse complète à la synchronisation et c'est lui qui compte.

import type { NumberLine } from "../lib/api";
import { sha256Hex } from "./sha256";

export const LIGHT_ENGINE = "algebra.linear_1var-light@1";

export interface LightKit {
  kind: "solution_set" | "boolean";
  salt: string;
  answer: string;
  signatures?: Record<string, string>;
  number_line_flip?: string | null;
  context?: string;
  context_misconception?: string | null;
}

export interface LightWork {
  steps: string[];
  final_answer?: string | null;
  number_line: NumberLine | null;
  context_answer: number | null;
  boolean?: boolean | null;
}

export interface LightVerdict {
  /** unknown : réponse que le moteur léger ne sait pas lire (correction différée au retour du réseau). */
  status: "correct" | "wrong" | "unknown";
  misconception: string | null;
  /** La réponse est juste mais il manque la droite graduée ou la réponse au problème. */
  missing: "number_line" | "context" | null;
}

const DIGITS: Record<string, string> = {};
"٠١٢٣٤٥٦٧٨٩".split("").forEach((d, i) => (DIGITS[d] = String(i)));
"۰۱۲۳۴۵۶۷۸۹".split("").forEach((d, i) => (DIGITS[d] = String(i)));

/** Même lecture que le serveur : chiffres arabes, virgule décimale, ≤ ≥ −, espaces ignorés. */
export function normalize(s: string): string {
  return s
    .replace(/[٠-٩۰-۹]/g, (d) => DIGITS[d])
    .replace(/[٫,]/g, ".")
    .replace(/[−–]/g, "-")
    .replace(/[≤⩽]/g, "<=")
    .replace(/[≥⩾]/g, ">=")
    .replace(/==/g, "=")
    .replace(/\s+/g, "")
    .replace(/X/g, "x");
}

const gcd = (a: bigint, b: bigint): bigint => (b === 0n ? (a < 0n ? -a : a) : gcd(b, a % b));

function decimal(s: string): [bigint, bigint] | null {
  const m = /^([+-]?)(\d+)(?:\.(\d+))?$/.exec(s) ?? /^([+-]?)()\.(\d+)$/.exec(s);
  if (!m) return null;
  const frac = m[3] ?? "";
  const p = BigInt((m[2] || "0") + frac) * (m[1] === "-" ? -1n : 1n);
  return [p, 10n ** BigInt(frac.length)];
}

/** « -3 », « 1.5 », « 7/2 », « (-3) » -> fraction irréductible « p/q » (q > 0), ou null. */
export function rational(s: string): string | null {
  s = s.replace(/^\((.*)\)$/, "$1");
  const parts = s.split("/");
  if (parts.length > 2) return null;
  const a = decimal(parts[0]);
  const b = parts.length === 2 ? decimal(parts[1].replace(/^\((.*)\)$/, "$1")) : ([1n, 1n] as [bigint, bigint]);
  if (!a || !b || b[0] === 0n) return null;
  let p = a[0] * b[1];
  let q = a[1] * b[0];
  if (q < 0n) [p, q] = [-p, -q];
  const g = gcd(p, q) || 1n;
  return `${p / g}/${q / g}`;
}

const OPS: [string, string, string][] = [
  // opérateur, clé si « x op n », clé si « n op x »
  ["<=", "le", "ge"],
  [">=", "ge", "le"],
  ["<", "lt", "gt"],
  [">", "gt", "lt"],
  ["=", "eq", "eq"],
];

/** Forme canonique d'une réponse résolue (« x > -3 », « -3 < x », « x = 7/2 », « 5 ») ; null sinon. */
export function solvedKey(text: string): string | null {
  const s = normalize(text);
  if (!s) return null;
  for (const [op, direct, flipped] of OPS) {
    const i = s.indexOf(op);
    if (i < 0) continue;
    const left = s.slice(0, i);
    const right = s.slice(i + op.length);
    if (left === "x") {
      const n = rational(right);
      return n ? `${direct}:${n}` : null;
    }
    if (right === "x") {
      const n = rational(left);
      return n ? `${flipped}:${n}` : null;
    }
    return null;
  }
  const n = rational(s);
  return n ? `eq:${n}` : null;
}

export const lightHash = (salt: string, key: string) => sha256Hex(`${salt}|${key}`).slice(0, 16);

function numberLineKey(nl: NumberLine): string | null {
  const n = rational(normalize(String(nl.bound)));
  if (!n) return null;
  return `${nl.side === "right" ? (nl.closed ? "ge" : "gt") : nl.closed ? "le" : "lt"}:${n}`;
}

export function lightCheck(kit: LightKit, work: LightWork, needs: { number_line: boolean; context: boolean }): LightVerdict {
  const unknown: LightVerdict = { status: "unknown", misconception: null, missing: null };
  if (kit.kind === "boolean") {
    if (work.boolean == null) return unknown;
    const ok = lightHash(kit.salt, String(work.boolean)) === kit.answer;
    return { status: ok ? "correct" : "wrong", misconception: null, missing: null };
  }
  const text = work.steps.length ? work.steps[work.steps.length - 1] : (work.final_answer ?? "");
  const key = solvedKey(text);
  if (!key) return unknown;
  const h = lightHash(kit.salt, key);
  if (h !== kit.answer) return { status: "wrong", misconception: kit.signatures?.[h] ?? null, missing: null };
  // Réponse juste : la droite graduée est comparée à la réponse de l'élève, la réponse au problème au kit.
  if (work.number_line?.bound) {
    const drawn = numberLineKey(work.number_line);
    if (drawn !== key) {
      const sameBoundAndSide = drawn !== null && drawn.split(":")[1] === key.split(":")[1] && drawn[0] === key[0];
      return { status: "wrong", misconception: sameBoundAndSide ? (kit.number_line_flip ?? null) : null, missing: null };
    }
  }
  if (kit.context) {
    if (work.context_answer == null) return { status: "wrong", misconception: null, missing: "context" };
    if (lightHash(kit.salt, String(work.context_answer)) !== kit.context)
      return { status: "wrong", misconception: kit.context_misconception ?? null, missing: null };
  }
  const missing = needs.number_line && !work.number_line?.bound ? "number_line" : null;
  return { status: "correct", misconception: null, missing };
}
