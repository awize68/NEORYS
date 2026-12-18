import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, rememberOfflineUser, ssoLogoutStore, tokenStore, type Me } from "./api";
import { asLocale, useI18n } from "../i18n";

interface AuthState {
  user: Me | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<Me>;
  /** Session ouverte par la connexion ENT (jeton NEORYS déjà obtenu). */
  loginWithToken: (token: string, user: Me, ssoLogoutUrl?: string) => void;
  /** Renvoie true si le navigateur part vers Keycloak pour fermer aussi la session ENT. */
  logout: () => boolean;
  /** Met à jour le compte affiché (après un changement de langue, par exemple). */
  setUser: (user: Me) => void;
}

/** Langue choisie sur l'écran de connexion, par la personne qui va se connecter (pas celle d'avant). */
export const LOGIN_CHOICE = "neorys.locale.login";

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const { locale, setLocale } = useI18n();

  // La langue du compte (ou, à défaut, celle de l'établissement) s'impose une fois connecté.
  useEffect(() => {
    const l = asLocale(user?.locale);
    if (l && l !== locale) setLocale(l);
  }, [user?.locale, locale, setLocale]);

  useEffect(() => {
    if (!tokenStore.get()) {
      setLoading(false);
      return;
    }
    api<Me>("/api/auth/me")
      .then(setUser)
      // Sans réseau, la session reste ouverte (le jeton n'est effacé que sur un refus du serveur, dans api()).
      .catch(() => undefined)
      .finally(() => setLoading(false));
  }, []);

  // Langue choisie sur l'écran de connexion (avant d'avoir un compte) : elle est enregistrée sur le compte
  // à la connexion, au lieu d'être écrasée par la langue par défaut de l'établissement.
  const adoptChosenLocale = useCallback(async (me: Me): Promise<Me> => {
    const chosen = asLocale(sessionStorage.getItem(LOGIN_CHOICE));
    sessionStorage.removeItem(LOGIN_CHOICE);
    if (!chosen || chosen === me.locale || !(me.locales ?? []).includes(chosen)) return me;
    try {
      return await api<Me>("/api/auth/me", { method: "PATCH", body: JSON.stringify({ locale: chosen }) });
    } catch {
      return me;
    }
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const res = await api<{ access_token: string; user: Me }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    tokenStore.set(res.access_token);
    rememberOfflineUser(res.user);
    ssoLogoutStore.clear();
    const me = await adoptChosenLocale(res.user);
    setUser(me);
    return me;
  }, [adoptChosenLocale]);

  const loginWithToken = useCallback((token: string, me: Me, ssoLogoutUrl?: string) => {
    tokenStore.set(token);
    rememberOfflineUser(me);
    if (ssoLogoutUrl) ssoLogoutStore.set(ssoLogoutUrl);
    else ssoLogoutStore.clear();
    setUser(me);
    void adoptChosenLocale(me).then((u) => u !== me && setUser(u));
  }, [adoptChosenLocale]);

  const logout = useCallback(() => {
    const sso = ssoLogoutStore.get();
    tokenStore.clear();
    ssoLogoutStore.clear();
    // Appareil partagé : les données de l'élève restent rangées sous son identifiant (effaçables depuis
    // « Hors connexion ») ; ses réponses en attente partiront à sa prochaine connexion.
    rememberOfflineUser(null);
    setUser(null);
    if (sso) {
      window.location.assign(sso);
      return true;
    }
    return false;
  }, []);

  return (
    <AuthContext.Provider value={{ user, loading, login, loginWithToken, logout, setUser }}>{children}</AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth hors AuthProvider");
  return ctx;
}

export function homePath(user: Me): string {
  if (user.role === "student") return "/moi";
  if (user.role === "parent") return "/famille";
  return "/mes-classes";
}
