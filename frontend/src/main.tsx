import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import { Loading } from "./components/ui";
import "./index.css";
import { AuthProvider, homePath, useAuth } from "./lib/auth";
import { I18nProvider } from "./i18n";
import Admin from "./pages/Admin";
import SchoolAdmin from "./pages/SchoolAdmin";
import { CourseChapters, MyClasses, StudentChapter, StudentFolder, StudentHome } from "./pages/Home";
import { StudentCapsulePage, TeacherCapsulePage } from "./pages/CapsulePage";
import ChapterSummaryPage from "./pages/ChapterSummaryPage";
import Dashboard from "./pages/Dashboard";
import ClassTestsPage from "./pages/ClassTests";
import Exercise from "./pages/Exercise";
import { AccountPage, ChildPage, FamilyHome, NotificationsPage } from "./pages/Family";
import { SoonPage, VieDeClasseHome } from "./pages/VieDeClasse";
import { ReportPage } from "./pages/Releve";
import { CourseLibraryPage, CourseSubjectPage } from "./pages/CourseLibrary";
import { ComprendrePage } from "./pages/Comprendre";
import { AttendancePage, CallListPage, CallSheetPage } from "./pages/VieScolaire";
import RephrasingsPage from "./pages/Rephrasings";
import EntCallback from "./pages/EntCallback";
import { GradePlanPage } from "./pages/Grades";
import MoodleAdmin from "./pages/MoodleAdmin";
import MoodleLaunch from "./pages/MoodleLaunch";
import Login from "./pages/Login";
import MyProgress from "./pages/MyProgress";
import OfflinePage from "./pages/OfflinePage";
import { ExamAttemptPage, ExamsPage, LocalAttemptPage } from "./pages/ExamsPage";
import { ExamPaperAdmin, ExamsAdmin } from "./pages/ExamsAdmin";
import ReferentialPage from "./pages/Referential";
import ResourceAnalysisPage from "./pages/ResourceAnalysis";
import ResourcesPage from "./pages/Resources";
import ReviewQueuePage from "./pages/ReviewQueue";
import Sandbox from "./pages/Sandbox";
import StudentPage from "./pages/StudentPage";

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } } });

function Protected() {
  const { user, loading } = useAuth();
  if (loading) return <Loading />;
  if (!user) return <Navigate to="/connexion" replace />;
  return <Layout />;
}

/** « M'exercer » (élève, avec le tuteur) ou « Analyser une réponse » (enseignant, analyse complète). */
function Practice() {
  const { user } = useAuth();
  return user?.role === "student" ? <Exercise /> : <Sandbox />;
}

function Home() {
  const { user } = useAuth();
  return user ? <Navigate to={homePath(user)} replace /> : <Navigate to="/connexion" replace />;
}

// Application installable (lot S5) : le service worker garde l'application elle-même pour l'ouvrir sans réseau.
// Il n'est accepté par le navigateur qu'en HTTPS ou sur localhost (voir docs/18-hors-connexion.md).
if ("serviceWorker" in navigator && window.isSecureContext) {
  window.addEventListener("load", () => void navigator.serviceWorker.register("/sw.js").catch(() => undefined));
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <I18nProvider>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/connexion" element={<Login />} />
            <Route path="/connexion/ent" element={<EntCallback />} />
            <Route path="/connexion/moodle" element={<MoodleLaunch />} />
            <Route element={<Protected />}>
              <Route path="/" element={<Home />} />
              <Route path="/cours/:courseCode" element={<Dashboard />} />
              <Route path="/cours/:courseCode/eleves/:studentId" element={<StudentPage />} />
              <Route path="/moi" element={<StudentHome />} />
              <Route path="/moi/parcours" element={<MyProgress />} />
              <Route path="/moi/hors-connexion" element={<OfflinePage />} />
              <Route path="/moi/notes/:recordId" element={<GradePlanPage />} />
              <Route path="/moi/examens" element={<ExamsPage />} />
              <Route path="/moi/examens/travail/:attemptId" element={<ExamAttemptPage />} />
              <Route path="/moi/examens/local/:localId" element={<LocalAttemptPage />} />
              <Route path="/annales" element={<ExamsAdmin />} />
              <Route path="/moodle" element={<MoodleAdmin />} />
              <Route path="/annales/:paperId" element={<ExamPaperAdmin />} />
              <Route path="/moi/dossiers/:courseCode" element={<StudentFolder />} />
              <Route path="/moi/cours/:courseCode/chapitres/:packCode" element={<StudentChapter />} />
              <Route path="/mes-classes" element={<MyClasses />} />
              <Route path="/mes-classes/:courseCode" element={<CourseChapters />} />
              <Route path="/moi/exercices" element={<StudentPage self />} />
              <Route path="/moi/chapitres/:packCode" element={<ChapterSummaryPage />} />
              <Route path="/moi/capsules/:capsuleId" element={<StudentCapsulePage />} />
              <Route path="/cours/:courseCode/capsules/:capsuleId" element={<TeacherCapsulePage />} />
              <Route path="/cours/:courseCode/controles" element={<ClassTestsPage />} />
              <Route path="/cours/:courseCode/ressources" element={<ResourcesPage />} />
              <Route path="/cours/:courseCode/ressources/:resourceId" element={<ResourceAnalysisPage />} />
              <Route path="/cours/:courseCode/a-valider" element={<ReviewQueuePage />} />
              <Route path="/referentiel" element={<ReferentialPage />} />
              <Route path="/referentiel/reformulations" element={<RephrasingsPage />} />
              <Route path="/essai" element={<Practice />} />
              <Route path="/admin" element={<Admin />} />
              <Route path="/etablissement" element={<SchoolAdmin />} />
              <Route path="/accueil" element={<VieDeClasseHome />} />
              <Route path="/notes" element={<ReportPage />} />
              <Route path="/mes-cours" element={<CourseLibraryPage />} />
              <Route path="/comprendre" element={<ComprendrePage />} />
              <Route path="/vie-scolaire" element={<AttendancePage />} />
              <Route path="/appel" element={<CallListPage />} />
              <Route path="/appel/:courseCode" element={<CallSheetPage />} />
              <Route path="/mes-cours/:courseCode" element={<CourseSubjectPage />} />
              <Route path="/bientot/:module" element={<SoonPage />} />
              <Route path="/famille" element={<FamilyHome />} />
              <Route path="/famille/enfants/:childId" element={<ChildPage />} />
              <Route path="/notifications" element={<NotificationsPage />} />
              <Route path="/compte" element={<AccountPage />} />
            </Route>
            <Route path="*" element={<Home />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
      </I18nProvider>
    </QueryClientProvider>
  </StrictMode>,
);
