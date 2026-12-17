import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { type Me } from "../lib/api";
import { useAuth } from "../lib/auth";
import { getLocale, t } from "../i18n";

/** Arrivée depuis le bouton « Mon tuteur » de Moodle : le ticket à usage unique est échangé contre une session. */
export default function MoodleLaunch() {
  const { loginWithToken } = useAuth();
  const nav = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return; // le ticket ne sert qu'une fois (double rendu du mode strict)
    started.current = true;
    const ticket = new URLSearchParams(window.location.hash.slice(1)).get("t");
    window.history.replaceState(null, "", window.location.pathname); // le ticket ne reste pas dans l'historique
    if (!ticket) {
      setError(t("moodle.launch.expired"));
      return;
    }
    fetch("/api/lti/exchange", {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept-Language": getLocale() },
      body: JSON.stringify({ ticket }),
    })
      .then(async (r) => {
        const body = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : t("moodle.launch.failed"));
        const res = body as { access_token: string; user: Me; target: string };
        loginWithToken(res.access_token, res.user);
        nav(res.target.startsWith("/") ? res.target : "/", { replace: true });
      })
      .catch((e) => setError(e instanceof Error ? e.message : t("moodle.launch.failed")));
  }, [loginWithToken, nav]);

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-brand-50 to-white p-6">
      <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-6 text-center shadow-sm">
        {error ? (
          <>
            <p className="text-sm text-rose-700">{error}</p>
            <Link to="/connexion" className="mt-4 inline-block text-sm text-brand-700 hover:underline">{t("moodle.launch.login")}</Link>
          </>
        ) : (
          <p className="text-sm text-slate-600">{t("moodle.launch.opening")}</p>
        )}
      </div>
    </div>
  );
}
