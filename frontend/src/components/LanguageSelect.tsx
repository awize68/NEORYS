import { api, type Me } from "../lib/api";
import { useAuth } from "../lib/auth";
import { asLocale, LOCALE_NAMES, LOCALES, t, useI18n, type Locale } from "../i18n";

/** Choix de la langue : parmi celles de l'établissement une fois connecté, enregistré sur le compte. */
export default function LanguageSelect() {
  const { locale, setLocale } = useI18n();
  const { user, setUser } = useAuth();
  const offered = (user?.locales ?? [...LOCALES]).map(asLocale).filter((l): l is Locale => l !== null);
  if (offered.length < 2) return null;
  async function choose(value: string) {
    const l = asLocale(value);
    if (!l) return;
    if (user) setUser(await api<Me>("/api/auth/me", { method: "PATCH", body: JSON.stringify({ locale: l }) }));
    setLocale(l);
  }
  return (
    <select
      aria-label={t("common.language")}
      value={locale}
      onChange={(e) => void choose(e.target.value)}
      className="rounded-md border border-slate-200 bg-white px-2 py-1 text-sm text-slate-600"
    >
      {offered.map((l) => (
        <option key={l} value={l} lang={l}>
          {LOCALE_NAMES[l]}
        </option>
      ))}
    </select>
  );
}
