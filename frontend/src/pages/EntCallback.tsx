import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { type Me } from "../lib/api";
import { homePath, useAuth } from "../lib/auth";
import { ENT_FLOW_KEY } from "./Login";

interface ExchangeOut {
  access_token: string;
  user: Me;
  logout_url: string;
}

/** Retour de Keycloak après la connexion par l'ENT : le code est échangé une seule fois contre une session NEORYS. */
export default function EntCallback() {
  const { loginWithToken } = useAuth();
  const nav = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const [ssoLogout, setSsoLogout] = useState<string | null>(null);
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return; // le code ne sert qu'une fois (double rendu du mode strict)
    started.current = true;
    const q = new URLSearchParams(window.location.search);
    const flow = sessionStorage.getItem(ENT_FLOW_KEY);
    sessionStorage.removeItem(ENT_FLOW_KEY);
    if (q.get("error")) {
      setError(q.get("error") === "access_denied" ? "Connexion annulée." : "L'ENT a refusé la connexion.");
      return;
    }
    const code = q.get("code");
    const state = q.get("state");
    if (!code || !state || !flow) {
      setError("La connexion a expiré : recommence depuis l'écran de connexion.");
      return;
    }
    fetch("/api/auth/oidc/exchange", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code, state, flow }),
    })
      .then(async (r) => {
        const body = await r.json().catch(() => ({}));
        if (!r.ok) {
          // Compte refusé : la session ENT reste ouverte, on propose de la fermer (poste partagé).
          if (body.logout_url) setSsoLogout(body.logout_url);
          throw new Error(typeof body.detail === "string" ? body.detail : "Connexion impossible");
        }
        const res = body as ExchangeOut;
        loginWithToken(res.access_token, res.user, res.logout_url || undefined);
        nav(homePath(res.user), { replace: true });
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Connexion impossible"));
  }, [loginWithToken, nav]);

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-brand-50 to-white p-6">
      <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-6 text-center shadow-sm">
        {error ? (
          <>
            <p className="text-slate-800">{error}</p>
            {ssoLogout ? (
              <a href={ssoLogout} className="mt-4 inline-block text-sm font-medium text-brand-700 hover:underline">
                Se déconnecter de l'ENT et revenir à l'écran de connexion
              </a>
            ) : (
              <Link to="/connexion" className="mt-4 inline-block text-sm font-medium text-brand-700 hover:underline">
                Revenir à l'écran de connexion
              </Link>
            )}
          </>
        ) : (
          <p className="text-slate-600">Connexion par l'ENT…</p>
        )}
      </div>
    </div>
  );
}
