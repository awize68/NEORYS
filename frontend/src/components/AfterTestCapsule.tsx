import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { t } from "../i18n";
import { api } from "../lib/api";

/** Après un contrôle : la capsule qui reprend l'erreur qui résiste, si le professeur l'a validée (docs/28).
 * Rien ne s'affiche sinon (pas de capsule, déjà réussie, ou déjà une capsule aujourd'hui). */
export function AfterTestCapsule({ record }: { record: string }) {
  const q = useQuery({
    queryKey: ["capsule-after-test", record],
    queryFn: () => api<{ capsule: { id: string; title: string; course: string } | null }>(`/api/students/me/capsules/after-test/${record}`),
  });
  const c = q.data?.capsule;
  if (!c) return null;
  return (
    <div className="rounded-xl border border-violet-200 bg-violet-50 p-4">
      <p className="font-medium text-slate-800">✨ {t("ex.capsuleAfterTest", { title: c.title })}</p>
      <p className="mt-1 text-sm text-slate-600">{t("ex.capsuleAfterTestWhy")}</p>
      <Link
        to={`/moi/capsules/${c.id}?cours=${encodeURIComponent(c.course)}`}
        className="mt-3 inline-block rounded-md bg-violet-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-violet-700"
      >
        {t("ex.openCapsule")}
      </Link>
    </div>
  );
}
