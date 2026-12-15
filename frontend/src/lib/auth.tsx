import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ssoLogoutStore, tokenStore, type Me } from "./api";

interface AuthState {
  user: Me | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<Me>;
  /** Session ouverte par la connexion ENT (jeton NEORYS déjà obtenu). */
  loginWithToken: (token: string, user: Me, ssoLogoutUrl?: string) => void;
  /** Renvoie true si le navigateur part vers Keycloak pour fermer aussi la session ENT. */
  logout: () => boolean;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!tokenStore.get()) {
      setLoading(false);
      return;
    }
    api<Me>("/api/auth/me")
      .then(setUser)
      .catch(() => tokenStore.clear())
      .finally(() => setLoading(false));
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const res = await api<{ access_token: string; user: Me }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    tokenStore.set(res.access_token);
    ssoLogoutStore.clear();
    setUser(res.user);
    return res.user;
  }, []);

  const loginWithToken = useCallback((token: string, me: Me, ssoLogoutUrl?: string) => {
    tokenStore.set(token);
    if (ssoLogoutUrl) ssoLogoutStore.set(ssoLogoutUrl);
    else ssoLogoutStore.clear();
    setUser(me);
  }, []);

  const logout = useCallback(() => {
    const sso = ssoLogoutStore.get();
    tokenStore.clear();
    ssoLogoutStore.clear();
    setUser(null);
    if (sso) {
      window.location.assign(sso);
      return true;
    }
    return false;
  }, []);

  return (
    <AuthContext.Provider value={{ user, loading, login, loginWithToken, logout }}>{children}</AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth hors AuthProvider");
  return ctx;
}

export function homePath(user: Me): string {
  if (user.role === "student") return "/moi";
  const course = user.courses[0]?.code;
  return course ? `/cours/${course}` : "/referentiel";
}
