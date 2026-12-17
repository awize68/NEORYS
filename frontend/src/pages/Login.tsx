import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { homePath, useAuth } from "../lib/auth";
import { t } from "../i18n";
import LanguageSelect from "../components/LanguageSelect";

interface DemoAccounts {
  enabled: boolean;
  password?: string;
  accounts: { username: string; role: string; display_name: string }[];
}

interface OidcConfig {
  enabled: boolean;
  label: string | null;
}

export const ENT_FLOW_KEY = "neorys.ent-flow";

async function startEntLogin(): Promise<void> {
  const res = await api<{ authorization_url: string; flow: string }>("/api/auth/oidc/start", {
    method: "POST",
    body: JSON.stringify({ redirect_uri: `${window.location.origin}/connexion/ent` }),
  });
  sessionStorage.setItem(ENT_FLOW_KEY, res.flow);
  window.location.assign(res.authorization_url);
}


export default function Login() {
  const { user, login } = useAuth();
  const nav = useNavigate();
  const [username, setUsername] = useState(() => new URLSearchParams(window.location.search).get("u") ?? ""); // carte de connexion (QR)
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const demo = useQuery({ queryKey: ["demo-accounts"], queryFn: () => api<DemoAccounts>("/api/auth/demo-accounts") });
  const oidc = useQuery({ queryKey: ["oidc-config"], queryFn: () => api<OidcConfig>("/api/auth/oidc/config") });

  if (user) return <Navigate to={homePath(user)} replace />;

  async function doLogin(u: string, p: string) {
    setError(null);
    try {
      const me = await login(u, p);
      nav(homePath(me));
    } catch (e) {
      setError(e instanceof Error ? e.message : t("login.failed"));
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    void doLogin(username, password);
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-brand-50 to-white p-6">
      <div className="w-full max-w-md">
        <div className="mb-8 text-center">
          <h1 className="text-3xl font-bold tracking-tight text-brand-900">NEORYS</h1>
          <p className="mt-1 text-sm text-slate-500">{t("app.tagline")}</p>
          <div className="mt-3 flex justify-center"><LanguageSelect /></div>
        </div>
        {oidc.data?.enabled && (
          <div className="mb-4">
            <button
              type="button"
              onClick={() =>
                void startEntLogin().catch((e) => setError(e instanceof Error ? e.message : t("login.entFailed")))
              }
              className="w-full rounded-xl bg-brand-600 px-4 py-3 font-medium text-white shadow-sm hover:bg-brand-700"
            >
              {oidc.data.label}
            </button>
            <p className="mt-3 text-center text-xs text-slate-500">{t("login.or")}</p>
          </div>
        )}
        <form onSubmit={submit} className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <label className="block text-sm">
            <span className="text-slate-600">{t("login.username")}</span>
            <input className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" />
          </label>
          <label className="block text-sm">
            <span className="text-slate-600">{t("login.password")}</span>
            <input type="password" className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
          </label>
          {error && <p className="text-sm text-rose-600">{error}</p>}
          <button className="w-full rounded-md bg-brand-600 px-4 py-2 font-medium text-white hover:bg-brand-700">{t("login.submit")}</button>
        </form>

        {demo.data?.enabled && (
          <div className="mt-6 rounded-xl border border-dashed border-slate-300 bg-white/60 p-4">
            <p className="mb-3 text-xs font-medium uppercase tracking-wide text-slate-500">{t("login.demo")}</p>
            <div className="grid grid-cols-2 gap-2">
              {demo.data.accounts.map((a) => (
                <button
                  key={a.username}
                  type="button"
                  onClick={() => void doLogin(a.username, demo.data!.password ?? "demo")}
                  className="rounded-md border border-slate-200 bg-white px-3 py-2 text-start text-sm hover:border-brand-500 hover:bg-brand-50"
                >
                  <span className="block font-medium text-slate-800">{a.display_name}</span>
                  <span className="text-xs text-slate-500">{a.role === "admin" ? t("role.admin_short") : t(`role.${a.role}`)} · {a.username}</span>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
