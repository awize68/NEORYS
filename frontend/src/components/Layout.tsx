import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";

const ROLE_LABEL = { admin: "Administration", teacher: "Enseignant", student: "Élève" } as const;

export default function Layout() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  if (!user) return null;
  const course = user.courses[0]?.code;
  const links: { to: string; label: string }[] = [];
  if (user.role === "student") {
    links.push({ to: "/moi", label: "Mon parcours" });
    links.push({ to: "/essai", label: "M'exercer" });
  } else {
    if (course) links.push({ to: `/cours/${course}`, label: "Tableau de bord" });
    if (course) links.push({ to: `/cours/${course}/ressources`, label: "Ressources" });
    links.push({ to: "/referentiel", label: "Référentiel" });
    links.push({ to: "/referentiel/reformulations", label: "Reformulations IA" });
    links.push({ to: "/essai", label: "Analyser une réponse" });
    if (user.role === "admin") links.push({ to: "/admin", label: "Administration" });
  }
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-10 border-b border-slate-200 bg-white/90 backdrop-blur print:hidden">
        <div className="mx-auto flex max-w-7xl items-center gap-6 px-6 py-3">
          <div className="flex items-baseline gap-2">
            <span className="text-lg font-bold tracking-tight text-brand-900">NEORYS</span>
            <span className="hidden text-xs text-slate-400 sm:inline">Intelligence Beyond Learning</span>
          </div>
          <nav className="flex gap-1 text-sm">
            {links.map((l) => (
              <NavLink
                key={l.to}
                to={l.to}
                end={l.to !== "/moi"}
                className={({ isActive }) =>
                  `rounded-md px-3 py-1.5 ${isActive ? "bg-brand-50 font-medium text-brand-700" : "text-slate-600 hover:bg-slate-100"}`
                }
              >
                {l.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-sm">
            <span className="text-slate-600">
              {user.display_name} <span className="text-slate-400">· {ROLE_LABEL[user.role]}</span>
            </span>
            <button
              type="button"
              className="rounded-md border border-slate-200 px-3 py-1 text-slate-600 hover:bg-slate-50"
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
