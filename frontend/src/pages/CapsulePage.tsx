import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Card, ErrorBox, Loading } from "../components/ui";
import { api, type Brique, type CapsuleSummary } from "../lib/api";
import { getLocale, t } from "../i18n";

interface StudentCapsule {
  id: string;
  title: string;
  brique: Brique;
  passages: number;
}
interface TeacherCapsule extends CapsuleSummary {
  brique: Brique;
  sources: { title?: string; text?: string }[];
}
type Result = { decision: string; next_review: string | null; help_requested: boolean };

const ORIGIN = window.location.origin;

/** Le lecteur de capsule (même fichier que la démo) dans un cadre : on lui envoie la brique, il renvoie le
 * résultat quand l'élève clique « J'ai terminé ». */
function Reader({ brique, mode, onFinish, saved }: {
  brique: Brique;
  mode: "eleve" | "apercu";
  onFinish?: (p: Record<string, unknown>) => void;
  saved?: string | null;
}) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [height, setHeight] = useState(900);
  const finish = useRef(onFinish);
  finish.current = onFinish;
  useEffect(() => {
    // La brique part une seule fois : la renvoyer remettrait la capsule à zéro sous les yeux de l'élève.
    let sent = false;
    const send = () => {
      if (sent || !frame.current?.contentWindow) return;
      frame.current.contentWindow.postMessage({ type: "capsule:brique", brique, mode, locale: getLocale() }, ORIGIN);
    };
    const onMessage = (e: MessageEvent) => {
      if (e.origin !== ORIGIN || e.source !== frame.current?.contentWindow) return;
      const d = e.data ?? {};
      if (d.type === "capsule:pret") {
        send();
        sent = true;
      }
      if (d.type === "capsule:resultat" && d.final) finish.current?.(d);
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [brique, mode]);
  useEffect(() => {
    if (saved) frame.current?.contentWindow?.postMessage({ type: "capsule:enregistre", message: saved }, ORIGIN);
  }, [saved]);
  // Le cadre prend la hauteur de son contenu : une seule barre de défilement, celle de la page.
  useEffect(() => {
    const timer = setInterval(() => {
      const body = frame.current?.contentDocument?.body;
      if (body) setHeight(Math.max(600, Math.ceil(body.getBoundingClientRect().height) + 24));
    }, 500);
    return () => clearInterval(timer);
  }, []);
  return (
    <iframe
      ref={frame}
      title={t("capsule.interactive")}
      src="/capsules/lecteur.html"
      className="w-full rounded-xl border border-slate-200 bg-white"
      style={{ height }}
    />
  );
}

const VERDICT: Record<string, string> = {
  get valide() { return t("capsule.verdict.valide"); },
  get consolidation() { return t("capsule.verdict.consolidation"); },
  get remediation() { return t("capsule.verdict.remediation"); },
};

/** Élève : la capsule que le moteur lui a conseillée. */
export function StudentCapsulePage() {
  const { capsuleId = "" } = useParams();
  // ?cours= : capsule d'une autre matière que la première (après un contrôle, dossier « Cours »).
  const [params] = useSearchParams();
  const courseQs = params.get("cours") ? `?course=${encodeURIComponent(params.get("cours")!)}` : "";
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["capsule", capsuleId, courseQs], queryFn: () => api<StudentCapsule>(`/api/students/me/capsules/${capsuleId}${courseQs}`) });
  const [result, setResult] = useState<Result | null>(null);
  const save = useMutation({
    mutationFn: (payload: Record<string, unknown>) =>
      api<Result>(`/api/students/me/capsules/${capsuleId}/results${courseQs}`, { method: "POST", body: JSON.stringify({ payload }) }),
    onSuccess: (r) => {
      setResult(r);
      void qc.invalidateQueries({ queryKey: ["next"] });
      void qc.invalidateQueries({ queryKey: ["capsule-after-test"] });
      void qc.invalidateQueries({ queryKey: ["my-capsules"] });
      window.scrollTo({ top: 0, behavior: "smooth" });
    },
  });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div>
          <p className="text-sm text-slate-500">{t("capsule.suggested")}</p>
          <h1 className="text-2xl font-semibold text-slate-900">{q.data!.title}</h1>
        </div>
        <Link to="/essai" className="text-sm text-brand-700 hover:underline">
          {t("capsule.backToExercises")}
        </Link>
      </div>
      {result && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          <p className="font-medium">{t("capsule.saved")}</p>
          <p>{result.help_requested ? t("capsule.helpRequested") : VERDICT[result.decision]}</p>
          <Link to="/essai" className="mt-2 inline-block font-medium text-brand-700 hover:underline">
            {t("capsule.continue")}
          </Link>
        </div>
      )}
      {save.error && <ErrorBox error={save.error} />}
      <Reader
        brique={q.data!.brique}
        mode="eleve"
        onFinish={result || save.isPending ? undefined : (p) => save.mutate(p)}
        saved={result ? t("capsule.savedInProgress") : null}
      />
    </div>
  );
}

/** Enseignant : relire une capsule proposée dans le lecteur, puis la valider ou la rejeter. */
export function TeacherCapsulePage() {
  const { courseCode = "", capsuleId = "" } = useParams();
  const qc = useQueryClient();
  const nav = useNavigate();
  const q = useQuery({ queryKey: ["capsule-preview", capsuleId], queryFn: () => api<TeacherCapsule>(`/api/courses/${courseCode}/capsules/${capsuleId}`) });
  const decide = useMutation({
    mutationFn: (decision: "validate" | "reject") =>
      api(`/api/courses/${courseCode}/capsules/${capsuleId}/decision`, { method: "POST", body: JSON.stringify({ decision }) }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["review-queue"] });
      void qc.invalidateQueries({ queryKey: ["capsule-preview", capsuleId] });
      nav(`/cours/${courseCode}/a-valider`);
    },
  });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const c = q.data!;
  const what = c.target.kind === "prerequisite" ? (c.target.level ? t("capsule.prerequisiteOf", { level: c.target.level }) : t("capsule.prerequisite")) : t("capsule.misconception");
  return (
    <div className="space-y-4">
      <div>
        <Link to={`/cours/${courseCode}/a-valider`} className="text-sm text-brand-700 hover:underline">
          {t("common.backTo", { label: t("nav.toValidate") })}
        </Link>
        <h1 className="mt-1 text-2xl font-semibold text-slate-900">{t("capsule.title", { title: c.title })}</h1>
        <p className="text-sm text-slate-600">
          {what} : {c.target.label} ({c.target.code}). {c.origin === "ai" ? t("capsule.byAi") : t("capsule.withChapter")}{t("capsule.checked")}
          {c.origin === "ai" ? t("capsule.checkedAi") : ""}.
        </p>
      </div>
      <Card title={t("capsule.yourDecision")}>
        <div className="space-y-2 text-sm text-slate-700">
          <p>
            {t("capsule.decisionHint")}
          </p>
          {c.status === "proposed" ? (
            <div className="flex flex-wrap gap-2">
              <button type="button" disabled={decide.isPending} onClick={() => decide.mutate("validate")} className="rounded-md bg-brand-600 px-4 py-2 font-medium text-white hover:bg-brand-700 disabled:opacity-50">
                {t("capsule.validate")}
              </button>
              <button type="button" disabled={decide.isPending} onClick={() => decide.mutate("reject")} className="rounded-md border border-slate-300 px-4 py-2 text-slate-700 hover:bg-slate-50 disabled:opacity-50">
                {t("capsule.reject")}
              </button>
            </div>
          ) : (
            <p className="font-medium">{c.status === "validated" ? t("capsule.validated", { count: c.students }) : t("capsule.rejected") + (c.guard ? t("capsule.check", { guard: c.guard }) : "")}</p>
          )}
          {decide.error && <ErrorBox error={decide.error} />}
          {c.sources.length > 0 && (
            <details className="text-xs text-slate-500">
              <summary className="cursor-pointer">{t("capsule.sources", { count: c.sources.length })}</summary>
              <ul className="mt-1 list-disc space-y-1 ps-5">
                {c.sources.map((s, i) => (
                  <li key={i}>
                    <b>{s.title}</b> : {s.text}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      </Card>
      <Reader brique={c.brique} mode="apercu" />
    </div>
  );
}
