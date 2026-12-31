"use client";

import { useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { useAuthStore } from "@/lib/store";
import { studentResultsApi, type StudentResult, type StudentResultDetail } from "@/lib/api";
import toast from "react-hot-toast";
import {
  Trophy, CheckCircle, XCircle,
  Calendar, BookOpen, BarChart2, Loader2, AlertCircle, ArrowLeft, Medal
} from "lucide-react";

// ─── Helpers ─────────────────────────────────────────────────────────────────

function fmtDate(iso: string) {
  return new Date(iso).toLocaleDateString([], {
    year: "numeric", month: "short", day: "numeric",
  });
}

function fmtScore(obtained: number | null, max: number) {
  if (obtained === null) return `—/${max}`;
  return `${obtained}/${max}`;
}

function VerdictBadge({ verdict }: { verdict: string | null }) {
  if (!verdict) return <span className="text-muted-foreground text-xs">Not attempted</span>;
  const map: Record<string, { label: string; cls: string }> = {
    accepted:             { label: "Correct",       cls: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20" },
    correct:              { label: "Correct",       cls: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20" },
    wrong_answer:         { label: "Wrong",         cls: "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20" },
    incorrect:            { label: "Incorrect",     cls: "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20" },
    partial:              { label: "Partial",       cls: "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20" },
    manual_review:        { label: "Reviewed",      cls: "bg-blue-500/10 text-blue-600 dark:text-blue-400 border-blue-500/20" },
    compilation_error:    { label: "Compile Error", cls: "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20" },
    time_limit_exceeded:  { label: "TLE",           cls: "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20" },
    runtime_error:        { label: "Runtime Error", cls: "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20" },
  };
  const key = verdict.toLowerCase();
  const entry = map[key] ?? { label: verdict.replace(/_/g, " "), cls: "bg-muted text-muted-foreground border-border/40" };
  return (
    <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-md border ${entry.cls}`}>
      {entry.label}
    </span>
  );
}

// ─── Result Detail Modal ──────────────────────────────────────────────────────

function ResultDetailModal({
  examId,
  examTitle,
  onClose,
}: {
  examId: number;
  examTitle: string;
  onClose: () => void;
}) {
  const [detail, setDetail] = useState<StudentResultDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // Scroll-lock body while modal is mounted
  useEffect(() => {
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = prev; };
  }, []);

  // Escape key to close
  useEffect(() => {
    const handler = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onClose]);

  useEffect(() => {
    (async () => {
      try {
        const res = await studentResultsApi.detail(examId);
        setDetail(res.data.data);
      } catch (err: any) {
        setError(err?.response?.data?.errors?.detail || "Failed to load result details.");
      } finally {
        setLoading(false);
      }
    })();
  }, [examId]);

  return (
    <div
      className="fixed inset-0 z-[9999] bg-black/70 backdrop-blur-sm flex items-center justify-center p-4"
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div className="w-full max-w-2xl bg-card border border-border rounded-2xl shadow-2xl overflow-hidden">
        {/* Modal header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-border/60">
          <div>
            <h2 className="text-base font-bold text-foreground">{examTitle}</h2>
            <p className="text-xs text-muted-foreground mt-0.5">Result Breakdown</p>
          </div>
          <button
            onClick={onClose}
            className="h-8 w-8 flex items-center justify-center rounded-xl text-muted-foreground hover:text-foreground hover:bg-muted transition-colors cursor-pointer text-lg"
          >
            ✕
          </button>
        </div>

        {/* Modal body */}
        <div className="p-6 max-h-[70vh] overflow-y-auto space-y-4">
          {loading ? (
            <div className="flex items-center justify-center py-12">
              <Loader2 className="w-6 h-6 animate-spin text-primary" />
              <span className="ml-2 text-sm text-muted-foreground">Loading result…</span>
            </div>
          ) : error ? (
            <div className="rounded-xl bg-rose-500/10 border border-rose-500/20 p-4 text-rose-400 text-sm flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" /> {error}
            </div>
          ) : detail ? (
            <>
              {/* Summary cards */}
              <div className="grid grid-cols-3 gap-3">
                <div className="bg-background/60 border border-border/40 rounded-xl p-3 text-center">
                  <p className="text-[10px] text-muted-foreground uppercase tracking-wide">Score</p>
                  <p className="text-lg font-bold text-foreground mt-0.5">
                    {fmtScore(detail.marks_obtained, detail.max_marks)}
                  </p>
                </div>
                <div className="bg-background/60 border border-border/40 rounded-xl p-3 text-center">
                  <p className="text-[10px] text-muted-foreground uppercase tracking-wide">Percentage</p>
                  <p className="text-lg font-bold text-foreground mt-0.5">
                    {detail.percentage !== null ? `${detail.percentage}%` : "—"}
                  </p>
                </div>
                <div className="bg-background/60 border border-border/40 rounded-xl p-3 text-center">
                  <p className="text-[10px] text-muted-foreground uppercase tracking-wide">Status</p>
                  <p className="text-lg font-bold mt-0.5">
                    {detail.grade_status === "pass" ? (
                      <span className="text-emerald-400">Pass</span>
                    ) : detail.grade_status === "fail" ? (
                      <span className="text-rose-400">Fail</span>
                    ) : (
                      <span className="text-muted-foreground">—</span>
                    )}
                  </p>
                </div>
              </div>

              {/* Question breakdown */}
              {detail.questions.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">
                    Question Breakdown
                  </h3>
                  <div className="rounded-xl border border-border/50 overflow-hidden divide-y divide-border/40">
                    {detail.questions.map((q) => (
                      <div
                        key={q.order}
                        className="flex items-center justify-between px-4 py-3 bg-card/40 hover:bg-card/80 transition-colors gap-3"
                      >
                        <div className="flex items-center gap-3 min-w-0">
                          <span className="text-xs font-mono text-muted-foreground shrink-0 w-6">
                            Q{q.order}
                          </span>
                          <div className="min-w-0">
                            <p className="text-sm font-medium text-foreground truncate">{q.title}</p>
                            <p className="text-[10px] text-muted-foreground capitalize">
                              {q.question_type.replace(/_/g, " ")} · {q.marks} marks
                            </p>
                          </div>
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          <VerdictBadge verdict={q.verdict} />
                          <span className="text-sm font-bold text-foreground w-14 text-right">
                            {q.marks_earned !== null ? `${q.marks_earned}` : "—"}/{q.marks}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {detail.published_at && (
                <p className="text-[11px] text-muted-foreground text-right">
                  Results published {fmtDate(detail.published_at)}
                </p>
              )}
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}

// ─── Main Page ────────────────────────────────────────────────────────────────

export default function StudentResultsPage() {
  const router = useRouter();
  const { user, hasHydrated } = useAuthStore();
  const [results, setResults] = useState<StudentResult[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selectedExam, setSelectedExam] = useState<{ id: number; title: string } | null>(null);

  useEffect(() => {
    if (!hasHydrated) return;
    if (!user) { router.replace("/login"); return; }
    if (user.role !== "student") { router.replace("/"); return; }
  }, [user, hasHydrated, router]);

  const loadResults = useCallback(async () => {
    try {
      setLoading(true);
      setError("");
      const res = await studentResultsApi.list();
      setResults(res.data?.data ?? []);
    } catch (err: any) {
      setError(err?.response?.data?.errors?.detail || "Failed to load results.");
      toast.error("Failed to load results.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (user?.role === "student") loadResults();
  }, [user, loadResults]);

  if (!user) return null;

  return (
    <div className="flex-1 max-w-5xl mx-auto w-full p-4 sm:p-6 lg:p-8 space-y-6">

        {/* Page heading */}
        <div className="flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <Link
              href="/student/exams"
              className="h-8 w-8 flex items-center justify-center rounded-xl text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
              title="Back to exams"
            >
              <ArrowLeft className="w-4 h-4" />
            </Link>
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-foreground flex items-center gap-2">
                <Trophy className="w-5 h-5 text-amber-400" />
                My Results
              </h1>
              <p className="text-xs text-muted-foreground mt-0.5">Published exam results for your account</p>
            </div>
          </div>
          {!loading && results.length > 0 && (
            <span className="text-xs text-muted-foreground font-medium">
              {results.length} result{results.length !== 1 ? "s" : ""} published
            </span>
          )}
        </div>

        {/* Content */}
        {loading ? (
          <div className="space-y-3">
            {[...Array(3)].map((_, i) => (
              <div key={i} className="h-20 rounded-2xl bg-muted/40 animate-pulse border border-border/40" />
            ))}
          </div>
        ) : error ? (
          <div className="rounded-2xl border border-rose-500/20 bg-rose-500/5 p-8 text-center">
            <AlertCircle className="w-10 h-10 text-rose-400 mx-auto mb-3" />
            <h3 className="text-sm font-semibold text-foreground">Failed to load results</h3>
            <p className="text-xs text-muted-foreground mt-1">{error}</p>
            <button
              onClick={loadResults}
              className="mt-4 text-xs font-semibold text-primary hover:underline cursor-pointer"
            >
              Try again
            </button>
          </div>
        ) : results.length === 0 ? (
          <div className="rounded-2xl border border-border/60 bg-card/30 backdrop-blur-md p-12 text-center">
            <Medal className="w-12 h-12 text-muted-foreground/30 mx-auto mb-3" />
            <h3 className="text-base font-semibold text-foreground">No published results yet</h3>
            <p className="text-xs text-muted-foreground mt-1 max-w-md mx-auto">
              Your results will appear here once your examiner publishes them. Check back after your exam has been graded.
            </p>
            <Link
              href="/student/exams"
              className="inline-flex items-center gap-1.5 mt-5 text-xs font-semibold text-primary hover:underline"
            >
              <ArrowLeft className="w-3.5 h-3.5" /> Back to Exams
            </Link>
          </div>
        ) : (
          <div className="space-y-3">
            {results.map((result) => {
              const hasPassed = result.grade_status === "pass";
              const hasFailed = result.grade_status === "fail";

              return (
                <div
                  key={result.exam_id}
                  className="rounded-2xl border border-border/60 bg-card/50 backdrop-blur-md overflow-hidden hover:border-border hover:shadow-sm transition-all duration-200"
                >
                  <div className="flex items-center justify-between p-5 gap-4">
                    {/* Exam info */}
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2 flex-wrap mb-1">
                        <h3 className="text-sm font-bold text-foreground truncate">{result.exam_title}</h3>
                        {result.grade_status && (
                          <span className={`inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full border ${
                            hasPassed
                              ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/20"
                              : "bg-rose-500/10 text-rose-400 border-rose-500/20"
                          }`}>
                            {hasPassed ? <CheckCircle className="w-2.5 h-2.5" /> : <XCircle className="w-2.5 h-2.5" />}
                            {hasPassed ? "Pass" : "Fail"}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-3 text-[11px] text-muted-foreground flex-wrap">
                        {result.subject && (
                          <span className="flex items-center gap-1">
                            <BookOpen className="w-3 h-3" />{result.subject}
                          </span>
                        )}
                        <span className="flex items-center gap-1">
                          <Calendar className="w-3 h-3" />{fmtDate(result.scheduled_start)}
                        </span>
                        {result.published_at && (
                          <span className="text-emerald-500/80">Published {fmtDate(result.published_at)}</span>
                        )}
                      </div>
                    </div>

                    {/* Score (desktop) */}
                    <div className="text-center shrink-0 hidden sm:block">
                      <div className="flex items-baseline gap-0.5">
                        <span className="text-2xl font-bold text-foreground">{result.marks_obtained ?? "—"}</span>
                        <span className="text-sm text-muted-foreground">/{result.max_marks}</span>
                      </div>
                      {result.percentage !== null && (
                        <div className="flex items-center gap-1 justify-center mt-0.5">
                          <BarChart2 className="w-3 h-3 text-primary" />
                          <span className="text-xs font-semibold text-primary">{result.percentage}%</span>
                        </div>
                      )}
                    </div>

                    {/* Action */}
                    <button
                      id={`view-result-${result.exam_id}`}
                      onClick={() => setSelectedExam({ id: result.exam_id, title: result.exam_title })}
                      className="shrink-0 text-xs font-bold px-4 py-2 rounded-xl bg-primary/10 text-primary border border-primary/20 hover:bg-primary/20 transition-colors cursor-pointer"
                    >
                      View Result
                    </button>
                  </div>

                  {/* Mobile score */}
                  <div className="sm:hidden flex items-center justify-between px-5 pb-4 gap-3">
                    <span className="text-xs text-muted-foreground">
                      Score: <strong className="text-foreground">{fmtScore(result.marks_obtained, result.max_marks)}</strong>
                    </span>
                    {result.percentage !== null && (
                      <span className="text-xs font-semibold text-primary">{result.percentage}%</span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}

      {/* Detail modal */}
      {selectedExam && (
        <ResultDetailModal
          examId={selectedExam.id}
          examTitle={selectedExam.title}
          onClose={() => setSelectedExam(null)}
        />
      )}
    </div>
  );
}
