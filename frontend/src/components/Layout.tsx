import { useQuery } from "@tanstack/react-query";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { api, type ResourceList } from "../lib/api";
import { useAuth } from "../lib/auth";

const PACK = "maths-equations-inequations-1";

/** Nombre d'éléments qui attendent l'enseignant (propositions de l'IA à valider), affiché dans le menu. */
function usePending(course: string | undefined, enabled: boolean) {
  const res = useQuery({
    queryKey: ["resources", course],
    queryFn: () => api<ResourceList>(`/api/courses/${course}/resources`),
    enabled: enabled && !!course,
  });
  const reph = useQuery({
    queryKey: ["rephrasings", "proposed"],
    queryFn: () => api<{ counts: Record<string, number> }>(`/api/packs/${PACK}/rephrasings?status=proposed`),
    enabled,
  });
  const resources = res.data?.resources.reduce((n, r) => n + (r.items.proposed ?? 0) + (r.items.to_review ?? 0), 0) ?? 0;
  return { resources, rephrasings: reph.data?.counts.proposed ?? 0 };
}

const ROLE_LABEL = { admin: "Administration", teacher: "Enseignant", student: "Élève" } as const;

export default function Layout() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  const pending = usePending(user?.courses[0]?.code, !!user && user.role !== "student");
  if (!user) return null;
  const course = user.courses[0]?.code;
  const links: { to: string; label: string; badge?: number }[] = [];
  if (user.role === "student") {
    links.push({ to: "/moi", label: "Mon parcours" });
    links.push({ to: "/essai", label: "M'exercer" });
  } else {
    if (course) links.push({ to: `/cours/${course}`, label: "Tableau de bord" });
    if (course) links.push({ to: `/cours/${course}/ressources`, label: "Ressources", badge: pending.resources });
    links.push({ to: "/referentiel", label: "Référentiel" });
    links.push({ to: "/referentiel/reformulations", label: "Reformulations IA", badge: pending.rephrasings });
    links.push({ to: "/essai", label: "Analyser une réponse" });
    if (user.role === "admin") links.push({ to: "/admin", label: "Administration" });
  }
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-10 border-b border-slate-200 bg-white/90 backdrop-blur print:hidden">
        <div className="mx-auto flex max-w-7xl items-center gap-6 px-6 py-3">
          <div className="flex items-baseline gap-2">
            <span className="text-lg font-bold tracking-tight text-brand-900">NEORYS</span>
            <span className="hidden text-xs text-slate-400 2xl:inline">Intelligence Beyond Learning</span>
          </div>
          <nav className="flex gap-1 text-sm">
            {links.map((l) => (
              <NavLink
                key={l.to}
                to={l.to}
                end={l.to !== "/moi"}
                title={l.badge ? `${l.badge} proposition${l.badge > 1 ? "s" : ""} de l'IA à valider` : undefined}
                className={({ isActive }) =>
                  `inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-3 py-1.5 ${isActive ? "bg-brand-50 font-medium text-brand-700" : "text-slate-600 hover:bg-slate-100"}`
                }
              >
                {l.label}
                {!!l.badge && <span className="rounded-full bg-amber-500 px-1.5 text-[11px] font-semibold leading-5 text-white">{l.badge}</span>}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-sm">
            <span className="whitespace-nowrap text-slate-600">
              {user.display_name} <span className="text-slate-400">· {ROLE_LABEL[user.role]}</span>
            </span>
            <button
              type="button"
              className="whitespace-nowrap rounded-md border border-slate-200 px-3 py-1 text-slate-600 hover:bg-slate-50"
              onClick={() => {
                logout();
                nav("/connexion");
              }}
            >
              Se déconnecter
            </button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-6 py-6">
        <Outlet />
      </main>
    </div>
  );
}
