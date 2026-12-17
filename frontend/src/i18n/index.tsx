/**
 * Internationalisation de l'interface (lot S3 ; document de référence v1.3, section 20).
 *
 * - `fr.ts` est la langue source ; `en.ts` doit avoir TOUTES ses clés (vérifié par TypeScript) ;
 *   les autres langues (`ar.ts`) peuvent être partielles : une clé absente retombe sur l'anglais.
 * - Langue retenue : celle du compte (réglée par l'établissement), sinon le dernier choix de ce navigateur,
 *   sinon la langue du navigateur si elle est disponible, sinon le français.
 * - `t("cle", { n: 3 })` remplace {n} ; si `count` est donné, la clé `cle_one` / `cle_other` (ou `_zero`, `_two`,
 *   `_few`, `_many` selon la langue, Intl.PluralRules) est préférée.
 * - Le sens d'écriture (dir="rtl" pour l'arabe) et l'attribut lang sont posés sur <html> ; les styles utilisent
 *   des propriétés logiques (ms-, pe-, text-start...) pour se retourner seuls.
 * - Nombres, pourcentages et dates passent par Intl, selon la langue (fmtNumber, fmtPercent, fmtDate).
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { ar } from "./ar";
import { en } from "./en";
import { fr, type MessageKey } from "./fr";

export type { MessageKey };
export const LOCALES = ["fr", "en", "ar"] as const;
export type Locale = (typeof LOCALES)[number];
export const LOCALE_NAMES: Record<Locale, string> = { fr: "Français", en: "English", ar: "العربية" };
const RTL = new Set(["ar", "he", "fa", "ur"]);
const DICTS: Record<Locale, Partial<Record<MessageKey, string>>> = { fr, en, ar };
const STORE = "neorys.locale";

type Vars = Record<string, string | number | null | undefined>;

let current: Locale = initialLocale();

function isLocale(x: unknown): x is Locale {
  return typeof x === "string" && (LOCALES as readonly string[]).includes(x);
}

function initialLocale(): Locale {
  const saved = typeof localStorage !== "undefined" ? localStorage.getItem(STORE) : null;
  if (isLocale(saved)) return saved;
  const nav = typeof navigator !== "undefined" ? navigator.language.slice(0, 2) : "fr";
  return nav === "en" ? "en" : "fr";
}

function lookup(locale: Locale, key: string): string | undefined {
  return (DICTS[locale] as Record<string, string | undefined>)[key];
}

function resolveKey(locale: Locale, key: string, count: number | undefined): string {
  if (count !== undefined) {
    const cat = new Intl.PluralRules(locale).select(count);
    for (const k of [`${key}_${count === 0 ? "zero" : cat}`, `${key}_${cat}`, `${key}_other`]) {
      const v = lookup(locale, k) ?? (locale !== "fr" ? lookup("en", k) : undefined);
      if (v !== undefined) return v;
    }
  }
  return lookup(locale, key) ?? lookup("en", key) ?? lookup("fr", key) ?? key;
}

/** Traduction dans la langue courante. Utilisable hors des composants (libellés, messages d'erreur). */
export function t(key: MessageKey | `${MessageKey}_${string}` | string, vars?: Vars): string {
  const count = typeof vars?.count === "number" ? vars.count : undefined;
  const text = resolveKey(current, key, count);
  if (!vars) return text;
  return text.replace(/\{(\w+)\}/g, (_, name: string) => {
    const v = vars[name];
    if (v === null || v === undefined) return "";
    return typeof v === "number" ? fmtNumber(v) : String(v);
  });
}

export function getLocale(): Locale {
  return current;
}

export function isRtl(locale: Locale = current): boolean {
  return RTL.has(locale);
}

export function fmtNumber(n: number, opts?: Intl.NumberFormatOptions): string {
  return new Intl.NumberFormat(current, opts).format(n);
}

/** 0.67 → « 67 % » (fr), « 67% » (en), « ٦٧٪ » (ar). */
export function fmtPercent(ratio: number): string {
  return new Intl.NumberFormat(current, { style: "percent", maximumFractionDigits: 0 }).format(ratio);
}

export function fmtDate(d: string | Date, opts: Intl.DateTimeFormatOptions = { dateStyle: "medium" }): string {
  return new Intl.DateTimeFormat(current, opts).format(typeof d === "string" ? new Date(d) : d);
}

function apply(locale: Locale) {
  current = locale;
  document.documentElement.lang = locale;
  document.documentElement.dir = isRtl(locale) ? "rtl" : "ltr";
}

interface I18nState {
  locale: Locale;
  setLocale: (l: Locale) => void;
}

const Ctx = createContext<I18nState>({ locale: current, setLocale: () => {} });

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setState] = useState<Locale>(current);
  useEffect(() => apply(locale), [locale]);
  const setLocale = useCallback((l: Locale) => {
    if (!isLocale(l)) return;
    apply(l);
    localStorage.setItem(STORE, l);
    setState(l);
  }, []);
  const value = useMemo(() => ({ locale, setLocale }), [locale, setLocale]);
  // Changer de langue remonte l'arbre : tous les textes, y compris ceux calculés hors des composants, sont relus.
  return (
    <Ctx.Provider value={value}>
      <LocaleRoot key={locale}>{children}</LocaleRoot>
    </Ctx.Provider>
  );
}

function LocaleRoot({ children }: { children: ReactNode }) {
  return <>{children}</>;
}

export function useI18n(): I18nState & { t: typeof t } {
  return { ...useContext(Ctx), t };
}

export function asLocale(x: unknown): Locale | null {
  return isLocale(x) ? x : null;
}
