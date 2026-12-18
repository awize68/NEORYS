import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { ErrorBoundary } from "./ErrorBoundary";
import { useAuth } from "../lib/auth";
import { reviewQueueKey, type ReviewQueue } from "../pages/ReviewQueue";
import { t } from "../i18n";
import LanguageSelect from "./LanguageSelect";
import { startAutoSync, useOfflineStatus } from "../offline/sync";
import { examNavLabel, useMyExams } from "../pages/ExamsPage";
import { useChildren, useNotifications, useSelectedChild } from "../pages/Family";

/* Présentation globale « Vie de classe » : un menu latéral par rôle, en deux parties.
 * - Vie de classe : Accueil, Notes, Cahier de textes, Documents, Messagerie, Vie scolaire, Notifications.
 * - NEORYS : le tuteur, les exercices et les écrans d'expert, inchangés.
 * Les modules des lots suivants sont déjà à leur place, marqués « bientôt ». */

export interface MenuItem { to: string; label: string; icon: string; badge?: number; badgeTitle?: string; soon?: boolean }
export interface MenuSection { title: string; items: MenuItem[] }

const soon = (module: string, icon: string): MenuItem => ({ to: `/bientot/${module}`, label: t(`vdc.module.${module}`), icon, soon: true });

function useMenu(): MenuSection[] {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const role = user?.role;
  const isStaff = role === "teacher" || role === "admin";
  const course = pathname.match(/^\/(?:cours|mes-classes)\/([^/]+)/)?.[1] ?? user?.courses[0]?.code;
  const queue = useQuery({
    queryKey: reviewQueueKey(course),
    queryFn: () => api<ReviewQueue>(`/api/courses/${course}/review-queue`),
    enabled: isStaff && !!course,
  });
  const offline = useOfflineStatus();
  const myExams = useMyExams(role === "student");
  const notes = useNotifications(!!user);
  if (!user) return [];
  const unread = notes.data?.unread ?? 0;
  const notifItem: MenuItem = { to: "/notifications", label: t("notif.title"), icon: "🔔", badge: unread, badgeTitle: t("notif.unread", { count: unread }) };
  const home: MenuItem = { to: "/accueil", label: t("vdc.home"), icon: "🏠" };

  if (role === "parent") {
    return [
      { title: t("vdc.section.school"), items: [
        home, { to: "/vie-scolaire", label: t("vdc.module.attendance"), icon: "🗓️" },
        { to: "/notes", label: t("releve.title"), icon: "📊" },
        soon("timetable", "🕒"), soon("homework", "📘"), soon("messages", "✉️"), soon("documents", "📁"), notifItem,
      ] },
      { title: "NEORYS", items: [{ to: "/famille", label: t("vdc.neorys.revision"), icon: "🧭" }, { to: "/comprendre", label: t("explain.menu"), icon: "💬" }] },
    ];
  }
  if (role === "student") {
    const neorys: MenuItem[] = [
      { to: "/moi", label: t("nav.myClass"), icon: "🎒" },
      { to: "/moi/parcours", label: t("nav.myProgress"), icon: "📈" },
      { to: "/essai", label: t("nav.practice"), icon: "✏️" },
    ];
    const examLabel = examNavLabel(myExams);  // seulement aux niveaux d'examen (3e, 1re, Tle…)
    if (examLabel) neorys.push({ to: "/moi/examens", label: examLabel, icon: "🎓" });
    neorys.push({ to: "/moi/hors-connexion", label: t("nav.offline"), icon: "📶", badge: offline.pending, badgeTitle: t("offline.bannerPending", { count: offline.pending }) });
    return [
      { title: t("vdc.section.school"), items: [home, { to: "/vie-scolaire", label: t("vdc.module.attendance"), icon: "🗓️" }, { to: "/notes", label: t("releve.title"), icon: "📊" }, { to: "/mes-cours", label: t("lib.title"), icon: "📚" }, soon("timetable", "🕒"), soon("homework", "📘"), soon("messages", "✉️"), soon("documents", "📁"), notifItem] },
      { title: "NEORYS", items: neorys },
    ];
  }
  // Enseignant et responsable
  const school: MenuItem[] = [home, { to: "/appel", label: t("att.takeCall"), icon: "📝" }];
  if (role === "admin") school.push({ to: "/vie-scolaire", label: t("vdc.module.attendance"), icon: "🗓️" });
  if (course) school.push({ to: `/cours/${course}`, label: t("vdc.module.grades"), icon: "📊" });
  school.push(soon("timetable", "🕒"), soon("homework", "📘"), soon("messages", "✉️"));
  if (course) school.push({ to: `/cours/${course}/ressources`, label: t("vdc.module.documents"), icon: "📁" });
  school.push(notifItem);
  const neorys: MenuItem[] = [{ to: "/mes-classes", label: t("nav.myClasses"), icon: "🏫" }];
  if (course) {
    neorys.push({ to: `/cours/${course}`, label: t("nav.followClass"), icon: "👀" });
    neorys.push({ to: `/cours/${course}/ressources`, label: t("nav.prepareChapter"), icon: "🧩" });
    const n = queue.data?.counts.total ?? 0;
    neorys.push({ to: `/cours/${course}/a-valider`, label: t("nav.toValidate"), icon: "✅", badge: n, badgeTitle: t("nav.toValidateTitle", { count: n }) });
  }
  const tools: MenuItem[] = [
    { to: "/referentiel", label: t("nav.referential"), icon: "📚" },
    { to: "/referentiel/reformulations", label: t("nav.rephrasings"), icon: "💬" },
    { to: "/essai", label: t("nav.analyse"), icon: "🔍" },
  ];
  const sections: MenuSection[] = [];
  if (role === "admin") {
    sections.push({ title: t("vdc.section.admin"), items: [
      { to: "/etablissement", label: t("nav.mySchool"), icon: "🏛️" },
      { to: "/annales", label: t("nav.examPapers"), icon: "🗂️" },
      { to: "/moodle", label: t("nav.moodle"), icon: "🔗" },
      { to: "/admin", label: t("nav.admin"), icon: "⚙️" },
    ] });
  }
  return [{ title: t("vdc.section.school"), items: school }, ...sections, { title: "NEORYS", items: neorys }, { title: t("nav.tools"), items: tools }];
}

const itemCls = ({ isActive }: { isActive: boolean }) =>
  `flex items-center gap-2.5 rounded-md px-3 py-1.5 text-sm ${isActive ? "bg-brand-600 font-medium text-white" : "text-slate-700 hover:bg-slate-100"}`;

function Sidebar({ sections, onNavigate }: { sections: MenuSection[]; onNavigate?: () => void }) {
  return (
    <nav className="space-y-5" aria-label={t("vdc.menu")}>
      {sections.map((s) => (
        <div key={s.title}>
          <div className={`mb-1 px-3 text-[11px] font-semibold uppercase tracking-wider ${s.title === "NEORYS" ? "text-brand-700" : "text-slate-400"}`}>{s.title}</div>
          <ul className="space-y-0.5">
            {s.items.map((i) => (
              <li key={i.to + i.label}>
                <NavLink to={i.to} end className={itemCls} onClick={onNavigate} title={i.badge ? i.badgeTitle : undefined}>
                  <span aria-hidden className="w-5 text-center">{i.icon}</span>
                  <span className="flex-1 truncate">{i.label}</span>
                  {i.soon && <span className="rounded bg-slate-100 px-1.5 text-[10px] font-medium text-slate-500">{t("vdc.soon")}</span>}
                  {!!i.badge && <span className="rounded-full bg-amber-500 px-1.5 text-[11px] font-semibold leading-5 text-white">{i.badge}</span>}
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );
}

function ChildSwitcher() {
  const kids = useChildren(true);
  const child = useSelectedChild(true);
  const nav = useNavigate();
  const { pathname } = useLocation();
  const list = kids.data?.children ?? [];
  if (list.length === 0) return null;
  return (
    <div className="mb-5 rounded-lg border border-slate-200 bg-slate-50 p-3">
      <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">{t("vdc.child")}</div>
      {list.length === 1 ? (
        <div className="mt-1 text-sm font-semibold text-slate-900">{list[0].display_name}</div>
      ) : (
        <select
          className="mt-1 w-full rounded-md border border-slate-300 bg-white px-2 py-1 text-sm"
          value={child?.id ?? ""}
          onChange={(e) => {
            localStorage.setItem("neorys.child", e.target.value);
            window.dispatchEvent(new Event("neorys-child"));
            if (pathname.startsWith("/famille/enfants/")) nav(`/famille/enfants/${e.target.value}`);
          }}
        >
          {list.map((k) => <option key={k.id} value={k.id}>{k.display_name}</option>)}
        </select>
      )}
      {child && <div className="text-xs text-slate-500">{child.groups}</div>}
    </div>
  );
}

export default function Layout() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  const { pathname } = useLocation();
  const sections = useMenu();
  const offline = useOfflineStatus();
  const isStudent = user?.role === "student";
  const [open, setOpen] = useState(false);
  const drawer = useRef<HTMLDivElement>(null);
  useEffect(() => (isStudent ? startAutoSync() : undefined), [isStudent]);
  useEffect(() => setOpen(false), [pathname]);
  if (!user) return null;
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95 backdrop-blur print:hidden">
        <div className="flex items-center gap-3 px-4 py-2.5 sm:px-6">
          <button type="button" className="rounded-md border border-slate-200 px-2 py-1 text-slate-600 md:hidden" aria-label={t("vdc.menu")} aria-expanded={open} onClick={() => setOpen(!open)}>☰</button>
          <NavLink to="/accueil" className="flex min-w-0 items-baseline gap-2">
            <span className="text-lg font-bold tracking-tight text-brand-900">NEORYS</span>
            {user.institution ? (
              <span className="hidden max-w-72 truncate text-sm text-slate-500 sm:inline" title={user.institution}>{user.institution}</span>
            ) : (
              <span className="hidden text-xs text-slate-400 2xl:inline">{t("app.tagline")}</span>
            )}
          </NavLink>
          <div className="ms-auto flex items-center gap-2 text-sm sm:gap-3">
            <div className="hidden sm:block"><LanguageSelect /></div>
            <NavLink to="/compte" className="hidden whitespace-nowrap text-slate-600 hover:underline lg:inline" title={t("account.title")}>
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
      <div className="flex">
        <aside className="sticky top-[53px] hidden h-[calc(100vh-53px)] w-64 shrink-0 overflow-y-auto border-e border-slate-200 bg-white px-3 py-5 md:block print:hidden">
          {user.role === "parent" && <ChildSwitcher />}
          <Sidebar sections={sections} />
        </aside>
        {open && (
          <div className="fixed inset-0 z-30 md:hidden" role="dialog" aria-modal="true">
            <button type="button" className="absolute inset-0 bg-slate-900/30" aria-label={t("common.close")} onClick={() => setOpen(false)} />
            <div ref={drawer} className="absolute inset-y-0 start-0 w-72 overflow-y-auto bg-white px-3 py-5 shadow-xl">
              <div className="mb-4 flex items-center justify-between px-3">
                <NavLink to="/compte" className="text-sm text-slate-700">{user.display_name} <span className="text-slate-400">· {t(`role.${user.role}`)}</span></NavLink>
                <LanguageSelect />
              </div>
              {user.role === "parent" && <ChildSwitcher />}
              <Sidebar sections={sections} onNavigate={() => setOpen(false)} />
            </div>
          </div>
        )}
        <main className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-6xl">
            <ErrorBoundary resetKey={pathname}>
              <Outlet />
            </ErrorBoundary>
          </div>
        </main>
      </div>
    </div>
  );
}
