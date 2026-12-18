import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { ErrorBoundary } from "./ErrorBoundary";
import { useAuth } from "../lib/auth";
import { reviewQueueKey, type ReviewQueue } from "../pages/ReviewQueue";
import { t } from "../i18n";
import LanguageSelect from "./LanguageSelect";
import { startAutoSync, useOfflineStatus } from "../offline/sync";
import { examNavLabel, useMyExams } from "../pages/ExamsPage";
import { useNotifications } from "../pages/Family";

const linkCls = ({ isActive }: { isActive: boolean }) =>
  `inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-3 py-1.5 ${isActive ? "bg-brand-50 font-medium text-brand-700" : "text-slate-600 hover:bg-slate-100"}`;

/** Menu « Outils » : les écrans d'expert, hors du parcours quotidien de l'enseignant. */
function ToolsMenu({ links }: { links: { to: string; label: string }[] }) {
  const ref = useRef<HTMLDetailsElement>(null);
  const { pathname } = useLocation();
  useEffect(() => ref.current?.removeAttribute("open"), [pathname]);
  const active = links.some((l) => pathname === l.to);
  return (
    <details ref={ref} className="relative">
      <summary className={`${linkCls({ isActive: active })} cursor-pointer list-none`}>{t("nav.tools")} ▾</summary>
      <div className="absolute start-0 z-20 mt-1 w-56 rounded-md border border-slate-200 bg-white py-1 shadow-lg">
        {links.map((l) => (
          <NavLink key={l.to} to={l.to} end className={({ isActive }) => `block px-3 py-1.5 ${isActive ? "bg-brand-50 text-brand-700" : "text-slate-700 hover:bg-slate-50"}`}>
            {l.label}
          </NavLink>
        ))}
      </div>
    </details>
  );
}

export default function Layout() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  const { pathname } = useLocation();
  const course = pathname.match(/^\/(?:cours|mes-classes)\/([^/]+)/)?.[1] ?? user?.courses[0]?.code;
  const isTeacher = !!user && user.role !== "student" && user.role !== "parent";
  const queue = useQuery({
    queryKey: reviewQueueKey(course),
    queryFn: () => api<ReviewQueue>(`/api/courses/${course}/review-queue`),
    enabled: isTeacher && !!course,
  });
  const offline = useOfflineStatus();
  const isStudent = user?.role === "student";
  useEffect(() => (isStudent ? startAutoSync() : undefined), [isStudent]);
  const myExams = useMyExams(isStudent);
  const notes = useNotifications(!!user);
  if (!user) return null;
  const links: { to: string; label: string; badge?: number }[] = [];
  const tools: { to: string; label: string }[] = [];
  if (user.role === "parent") {
    links.push({ to: "/famille", label: t("nav.myChildren") });
  } else if (user.role === "student") {
    links.push({ to: "/moi", label: t("nav.myClass") });
    links.push({ to: "/moi/parcours", label: t("nav.myProgress") });
    const examLabel = examNavLabel(myExams);  // seulement aux niveaux d'examen (3e, 1re, Tle…)
    if (examLabel) links.push({ to: "/moi/examens", label: examLabel });
    links.push({ to: "/essai", label: t("nav.practice") });
    links.push({ to: "/moi/hors-connexion", label: t("nav.offline"), badge: offline.pending });
  } else {
    // Trois entrées pour le quotidien : suivre la classe, préparer un chapitre, valider ce que l'IA propose.
    links.push({ to: "/mes-classes", label: t("nav.myClasses") });
    if (course) {
      links.push({ to: `/cours/${course}`, label: t("nav.followClass") });
      links.push({ to: `/cours/${course}/ressources`, label: t("nav.prepareChapter") });
      links.push({ to: `/cours/${course}/a-valider`, label: t("nav.toValidate"), badge: queue.data?.counts.total ?? 0 });
    }
    tools.push({ to: "/referentiel", label: t("nav.referential") });
    tools.push({ to: "/referentiel/reformulations", label: t("nav.rephrasings") });
    tools.push({ to: "/essai", label: t("nav.analyse") });
    if (user.role === "admin") {
      tools.push({ to: "/etablissement", label: t("nav.mySchool") });
      tools.push({ to: "/annales", label: t("nav.examPapers") });  // le Responsable gère les annales
      tools.push({ to: "/moodle", label: t("nav.moodle") });  // et le branchement de Moodle
      tools.push({ to: "/admin", label: t("nav.admin") });
    }
  }
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-10 border-b border-slate-200 bg-white/90 backdrop-blur print:hidden">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3 sm:px-6">
          <div className="flex items-baseline gap-2">
            <span className="text-lg font-bold tracking-tight text-brand-900">NEORYS</span>
            {user.institution ? (
              <span className="hidden max-w-56 truncate text-sm text-slate-500 md:inline" title={user.institution}>{user.institution}</span>
            ) : (
              <span className="hidden text-xs text-slate-400 2xl:inline">{t("app.tagline")}</span>
            )}
          </div>
          <nav className="-mx-1 flex max-w-full items-center gap-1 overflow-x-auto text-sm">
            {links.map((l) => (
              <NavLink
                key={l.to}
                to={l.to}
                end
                title={l.badge ? (l.to === "/notifications" ? t("notif.unread", { count: l.badge }) : isStudent ? t("offline.bannerPending", { count: l.badge }) : t("nav.toValidateTitle", { count: l.badge })) : undefined}
                className={linkCls}
              >
                {l.label}
                {!!l.badge && <span className="rounded-full bg-amber-500 px-1.5 text-[11px] font-semibold leading-5 text-white">{l.badge}</span>}
              </NavLink>
            ))}
          </nav>
          {/* Hors de la barre défilante : son défilement horizontal coupait la liste déroulante. */}
          {tools.length > 0 && <div className="text-sm"><ToolsMenu links={tools} /></div>}
          <div className="ms-auto flex flex-wrap items-center justify-end gap-3 text-sm">
            <NavLink to="/notifications" className={linkCls} title={notes.data?.unread ? t("notif.unread", { count: notes.data.unread }) : t("notif.title")}>
              <span aria-hidden>🔔</span>
              <span className="sr-only">{t("notif.title")}</span>
              {!!notes.data?.unread && <span className="rounded-full bg-rose-600 px-1.5 text-[11px] font-semibold leading-5 text-white">{notes.data.unread}</span>}
            </NavLink>
            <LanguageSelect />
            <NavLink to="/compte" className="whitespace-nowrap text-slate-600 hover:underline" title={t("account.title")}>
              {user.display_name} <span className="text-slate-400">· {t(`role.${user.role}`)}</span>
            </NavLink>
            <button
              type="button"
              className="whitespace-nowrap rounded-md border border-slate-200 px-3 py-1 text-slate-600 hover:bg-slate-50"
              onClick={() => {
                if (!logout()) nav("/connexion");
              }}
            >
              {t("nav.logout")}
            </button>
          </div>
        </div>
        {isStudent && !offline.online && (
          <NavLink to="/moi/hors-connexion" className="block bg-amber-100 px-6 py-1.5 text-center text-sm text-amber-900">
            {t("offline.banner", { count: offline.pending })}
          </NavLink>
        )}
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        <ErrorBoundary resetKey={pathname}>
          <Outlet />
        </ErrorBoundary>
      </main>
    </div>
  );
}
