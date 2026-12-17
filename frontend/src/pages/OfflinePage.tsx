import { useState } from "react";
import { Card } from "../components/ui";
import { fmtDate, fmtNumber, t } from "../i18n";
import { downloadBundle, flush, useOfflineStatus } from "../offline/sync";
import { clearUserData, offlineUser } from "../offline/store";
import { useAuth } from "../lib/auth";

/** « Hors connexion » (lot S5) : télécharger le chapitre, voir et envoyer la file d'attente, effacer ses données
 * de ce téléphone (appareil partagé). */
export default function OfflinePage() {
  const { logout } = useAuth();
  const s = useOfflineStatus();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [progress, setProgress] = useState<string | null>(null);
  const [confirmClear, setConfirmClear] = useState(false);

  const run = (name: string, fn: () => Promise<unknown>) => {
    setBusy(name);
    setError(null);
    fn()
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => {
        setBusy(null);
        setProgress(null);
      });
  };
  const kb = (n: number) => fmtNumber(Math.max(1, Math.round(n / 1024)));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">{t("offline.title")}</h1>
        <p className="text-sm text-slate-500">{t("offline.intro")}</p>
      </div>
      <p className={`inline-flex items-center gap-2 rounded-full px-3 py-1 text-sm ${s.online ? "bg-emerald-50 text-emerald-800" : "bg-amber-100 text-amber-900"}`}>
        <span aria-hidden>{s.online ? "●" : "○"}</span>
        {s.online ? t("offline.online") : t("offline.offline")}
      </p>

      <Card title={t("offline.chapter")}>
        <div className="space-y-3 text-sm">
          {s.bundle ? (
            <p className="text-slate-700">
              {t("offline.chapterReady", { title: s.bundle.title, date: fmtDate(s.bundle.at), size: kb(s.bundle.size) })}
            </p>
          ) : (
            <p className="text-slate-500">{t("offline.noChapter")}</p>
          )}
          <button
            type="button"
            disabled={!!busy || !s.online}
            onClick={() => run("download", () => downloadBundle((d, n) => setProgress(t("offline.downloading", { done: d, total: n }))))}
            className="rounded-md bg-brand-600 px-4 py-2 font-medium text-white hover:bg-brand-700 disabled:opacity-40"
          >
            {s.bundle ? t("offline.update") : t("offline.download")}
          </button>
          {progress && <p className="text-xs text-slate-500">{progress}</p>}
          <p className="text-xs text-slate-500">{t("offline.howItWorks")}</p>
        </div>
      </Card>

      <Card title={t("offline.queue")}>
        <div className="space-y-3 text-sm">
          <p className="text-slate-700">{s.pending === 0 ? t("offline.queueEmpty") : t("offline.queueCount", { count: s.pending })}</p>
          {s.pending > 0 && (
            <button
              type="button"
              disabled={!!busy || !s.online}
              onClick={() => run("sync", flush)}
              className="rounded-md border border-brand-600 px-4 py-2 font-medium text-brand-700 hover:bg-brand-50 disabled:opacity-40"
            >
              {t("offline.sendNow")}
            </button>
          )}
          {s.lastSync && (
            <p className="text-xs text-slate-500">
              {t("offline.lastSync", { date: fmtDate(s.lastSync.at), count: s.lastSync.created })}
              {s.lastSync.diverged.length > 0 && <> {t("offline.diverged", { count: s.lastSync.diverged.length })}</>}
            </p>
          )}
        </div>
      </Card>

      <Card title={t("offline.sharedDevice")}>
        <div className="space-y-3 text-sm">
          <p className="text-slate-600">{t("offline.sharedIntro")}</p>
          {!confirmClear ? (
            <button type="button" onClick={() => setConfirmClear(true)} className="rounded-md border border-rose-300 px-4 py-2 text-rose-700 hover:bg-rose-50">
              {t("offline.clear")}
            </button>
          ) : (
            <div className="space-y-2 rounded-md border border-rose-200 bg-rose-50 p-3">
              <p className="text-rose-900">{s.pending > 0 ? t("offline.clearWithPending", { count: s.pending }) : t("offline.clearConfirm")}</p>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() =>
                    run("clear", async () => {
                      const uid = offlineUser.get();
                      if (uid) await clearUserData(uid, s.pending === 0);
                      if (!logout()) window.location.assign("/connexion");
                    })
                  }
                  className="rounded-md bg-rose-600 px-4 py-2 font-medium text-white hover:bg-rose-700"
                >
                  {t("offline.clearAndLogout")}
                </button>
                <button type="button" onClick={() => setConfirmClear(false)} className="rounded-md border border-slate-300 px-4 py-2 text-slate-700 hover:bg-white">
                  {t("common.cancel")}
                </button>
              </div>
            </div>
          )}
        </div>
      </Card>
      {error && <p className="text-sm text-rose-700">{error}</p>}
    </div>
  );
}
