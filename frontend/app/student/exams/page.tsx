"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { useAuthStore } from "@/lib/store";
import { examsApi, sessionsApi } from "@/lib/api";
import toast from "react-hot-toast";
import {
  BookOpen, Clock, Calendar, ChevronRight,
  CheckCircle, Timer, Play, Shield, Trophy, AlertCircle,
  Lock, Download, ExternalLink, RefreshCw, X, Laptop, Sparkles
} from "lucide-react";
import { cn } from "@/lib/utils";

interface Exam {
  id: number;
  title: string;
  description: string;
  scheduled_start: string;
  scheduled_end: string;
  duration_seconds: number;
  allowed_languages: string[];
  is_published: boolean;
  enrollment_status: string;
  question_count: number;
  require_lockdown_client?: boolean;
  /** True when admin has published the result for this exam */
  result_published?: boolean;
}

function formatDuration(seconds: number) {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  return h > 0 ? `${h}h ${m}m` : `${m}m`;
}

export default function StudentExamsPage() {
  const router = useRouter();
  const { user, hasHydrated } = useAuthStore();
  const [exams, setExams] = useState<Exam[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // Protected exam launch modal state
  const [protectedModalExam, setProtectedModalExam] = useState<Exam | null>(null);
  const [launchTicket, setLaunchTicket] = useState<string | null>(null);
  const [launchLoading, setLaunchLoading] = useState(false);
  const [launchError, setLaunchError] = useState<string | null>(null);
  const [showFallback, setShowFallback] = useState(false);
  const [fallbackCountdown, setFallbackCountdown] = useState(4);

  useEffect(() => {
    if (!hasHydrated) return;
    if (!user) {
      router.replace("/login");
      return;
    }
    if (user.role === "admin") {
      router.replace("/admin/dashboard");
      return;
    }
    if (user.role === "faculty") {
      router.replace("/admin/papers");
      return;
    }
  }, [user, hasHydrated, router]);

  const loadExams = async () => {
    try {
      setLoading(true);
      setError("");
      const res = await examsApi.myExams();
      const list = res.data?.data || res.data?.results || (Array.isArray(res.data) ? res.data : []);
      setExams(Array.isArray(list) ? list : []);
    } catch (err: any) {
      const msg = err.response?.data?.errors?.detail || "Failed to load assigned examinations.";
      setError(msg);
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (user && user.role === "student") {
      loadExams();
    }
  }, [user]);

  const handleEnterExam = (examId: number) => {
    router.push(`/student/exam/${examId}`);
  };

  const handleStartProtectedExam = async (exam: Exam) => {
    setProtectedModalExam(exam);
    setLaunchLoading(true);
    setLaunchError(null);
    setShowFallback(false);
    setFallbackCountdown(4);

    try {
      const res = await sessionsApi.getLaunchTicket(exam.id);
      const ticket = res.data?.data?.ticket;
      if (!ticket) {
        throw new Error("Did not receive a valid launch ticket from server.");
      }
      setLaunchTicket(ticket);

      // Deep link URI: examportal://protected-exam/<examId>?ticket=<ticket>&server=<server>
      const serverOrigin = typeof window !== "undefined" ? window.location.origin : "";
      const deepLink = `examportal://protected-exam/${exam.id}?ticket=${encodeURIComponent(ticket)}&server=${encodeURIComponent(serverOrigin)}`;

      // Attempt protocol launch
      window.location.href = deepLink;

      // Start fallback watchdog timer
      let count = 4;
      const interval = setInterval(() => {
        count -= 1;
        setFallbackCountdown(count);
        if (count <= 0) {
          clearInterval(interval);
          setShowFallback(true);
        }
      }, 1000);
    } catch (err: any) {
      const msg = err.response?.data?.errors?.detail || err.message || "Failed to generate protected exam launch ticket.";
      setLaunchError(msg);
      toast.error(msg);
    } finally {
      setLaunchLoading(false);
    }
  };

  const handleRetryLaunch = () => {
    if (protectedModalExam) {
      handleStartProtectedExam(protectedModalExam);
    }
  };

  if (!user) return null;

  return (
    <div className="flex-1 max-w-5xl mx-auto w-full p-4 sm:p-6 lg:p-8 space-y-6">
        {/* Welcome Greeting Banner */}
        <div className="rounded-2xl border border-border/60 bg-card/40 backdrop-blur-md p-6 sm:p-8 flex flex-col sm:flex-row sm:items-center justify-between gap-4 shadow-xs">
          <div>
            <div className="inline-flex items-center gap-2 mb-2 px-3 py-1 rounded-full bg-primary/10 border border-primary/20 text-primary text-xs font-semibold">
              <Shield className="w-3.5 h-3.5" /> Examination Session Active
            </div>
            <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-foreground">
              Hello, {user.full_name}
            </h1>
            <p className="text-xs sm:text-sm text-muted-foreground mt-1 max-w-xl">
              Welcome to the computer lab examination system. Only assigned assessments for which you are officially registered will appear below.
            </p>
          </div>
          <div className="hidden md:flex flex-col items-end gap-2 text-right">
            <div>
              <p className="text-xs font-semibold text-foreground font-mono">{user.email}</p>
              <p className="text-[11px] text-muted-foreground mt-0.5">Enrolled Candidate</p>
            </div>
            <Link
              href="/student/download-client"
              className="inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 rounded-xl bg-violet-500/10 text-violet-400 hover:bg-violet-500/20 border border-violet-500/20 transition-all"
            >
              <Download className="w-3.5 h-3.5" /> Download Exam Client
            </Link>
          </div>
        </div>

        {/* Exams List */}
        <div>
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-lg font-bold tracking-tight text-foreground flex items-center gap-2">
              <BookOpen className="w-4 h-4 text-primary" /> Assigned Examinations
            </h2>
            <span className="text-xs text-muted-foreground font-medium">
              {exams.length} paper{exams.length !== 1 ? "s" : ""} found
            </span>
          </div>

          {loading ? (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {[...Array(2)].map((_, i) => (
                <div key={i} className="h-48 rounded-2xl bg-muted/40 animate-pulse border border-border/40" />
              ))}
            </div>
          ) : error ? (
            <div className="rounded-2xl border border-rose-500/20 bg-rose-500/5 p-8 text-center">
              <AlertCircle className="w-10 h-10 text-rose-400 mx-auto mb-3" />
              <h3 className="text-sm font-semibold text-foreground">Failed to load examinations</h3>
              <p className="text-xs text-muted-foreground mt-1">{error}</p>
              <button
                onClick={loadExams}
                className="mt-4 text-xs font-semibold text-primary hover:underline cursor-pointer"
              >
                Try again
              </button>
            </div>
          ) : exams.length === 0 ? (
            <div className="rounded-2xl border border-border/60 bg-card/30 backdrop-blur-md p-12 text-center">
              <BookOpen className="w-12 h-12 text-muted-foreground/40 mx-auto mb-3" />
              <h3 className="text-base font-semibold text-foreground">No examinations assigned</h3>
              <p className="text-xs text-muted-foreground mt-1 max-w-md mx-auto">
                You do not have any active or upcoming examinations at this time. When a proctor registers you for a test, it will appear here.
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
              {exams.map((exam) => {
                const start = new Date(exam.scheduled_start);
                const end = new Date(exam.scheduled_end);
                const now = new Date();
                const earlyBufferMinutes = (exam as any).early_login_minutes ?? 30;
                const loginWindowStart = (exam as any).login_window_start
                  ? new Date((exam as any).login_window_start)
                  : new Date(start.getTime() - earlyBufferMinutes * 60 * 1000);

                const isExamStarted = start <= now && now <= end && exam.is_published;
                const isEarlyLogin = now >= loginWindowStart && now < start && exam.is_published;
                const canEnter = (isExamStarted || isEarlyLogin || (exam as any).can_student_enter) && exam.is_published;
                const isFuture = now < loginWindowStart;
                const isPast = end < now;
                const isCompleted = exam.enrollment_status === "completed";
                const isInProgress = exam.enrollment_status === "in_progress" || exam.enrollment_status === "started";
                const isProtected = Boolean(exam.require_lockdown_client);

                return (
                  <div
                    key={exam.id}
                    className={cn(
                      "rounded-2xl border-2 bg-card/50 backdrop-blur-md p-6 flex flex-col justify-between transition-all duration-200",
                      isProtected
                        ? "border-violet-500/30 hover:border-violet-500/60 shadow-violet-950/10 hover:shadow-lg"
                        : (canEnter || isInProgress) && !isCompleted
                        ? "border-primary/50 hover:border-primary hover:shadow-lg shadow-primary/5"
                        : "border-border/60 hover:border-border hover:shadow-sm"
                    )}
                  >
                    <div>
                      {/* Top Status & Exam Type Badge */}
                      <div className="flex items-center justify-between gap-3 mb-3">
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-bold text-muted-foreground uppercase tracking-widest font-mono">
                            ID: #{exam.id}
                          </span>
                          {/* Distinct Exam Type Badge */}
                          {isProtected ? (
                            <span className="inline-flex items-center gap-1 text-[11px] font-bold px-2 py-0.5 rounded-full bg-violet-500/15 text-violet-400 border border-violet-500/30">
                              <Lock className="w-3 h-3" /> Protected Exam
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                              <Shield className="w-3 h-3" /> Normal Exam
                            </span>
                          )}
                        </div>

                        {isCompleted ? (
                          <span className="inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20">
                            <CheckCircle className="w-3.5 h-3.5" /> Completed
                          </span>
                        ) : isInProgress ? (
                          <span className="inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20 animate-pulse">
                            <Play className="w-3 h-3 fill-emerald-500 text-emerald-500" /> Resumable
                          </span>
                        ) : isExamStarted ? (
                          <span className="inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-0.5 rounded-full bg-primary/10 text-primary border border-primary/20 animate-pulse">
                            <span className="w-1.5 h-1.5 rounded-full bg-primary" /> Live
                          </span>
                        ) : isEarlyLogin ? (
                          <span className="inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-0.5 rounded-full bg-blue-500/15 text-blue-500 border border-blue-500/30 animate-pulse">
                            <span className="w-1.5 h-1.5 rounded-full bg-blue-500" /> Early Login ({Math.max(1, Math.round((start.getTime() - now.getTime()) / 60000))}m)
                          </span>
                        ) : isFuture ? (
                          <span className="inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-0.5 rounded-full bg-amber-500/15 text-amber-600 dark:text-amber-400 border border-amber-500/20">
                            <Timer className="w-3.5 h-3.5" /> Upcoming
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-0.5 rounded-full bg-muted text-muted-foreground border border-border/40">
                            Ended
                          </span>
                        )}
                      </div>

                      {/* Title & Description */}
                      <h3 className="text-lg font-bold tracking-tight text-foreground leading-snug">
                        {exam.title}
                      </h3>
                      {exam.description && (
                        <p className="text-xs text-muted-foreground mt-1.5 line-clamp-2 leading-relaxed">
                          {exam.description}
                        </p>
                      )}

                      {/* Exam Environment Requirement Info Banner */}
                      {isProtected ? (
                        <div className="mt-3 flex items-center justify-between p-2.5 rounded-xl bg-violet-500/10 border border-violet-500/20 text-violet-300 text-xs font-medium">
                          <div className="flex items-center gap-2">
                            <Laptop className="w-4 h-4 text-violet-400 shrink-0" />
                            <span>Exam Client Required (macOS)</span>
                          </div>
                          <Link
                            href="/student/download-client"
                            className="text-[11px] text-violet-400 hover:text-white underline font-semibold flex items-center gap-1"
                          >
                            Get Client <ExternalLink className="w-3 h-3" />
                          </Link>
                        </div>
                      ) : (
                        <div className="mt-3 flex items-center gap-2 p-2.5 rounded-xl bg-muted/40 border border-border/40 text-muted-foreground text-xs font-medium">
                          <Shield className="w-4 h-4 text-emerald-400 shrink-0" />
                          <span>Browser Compatible (Normal Web Exam)</span>
                        </div>
                      )}

                      {/* Metadata Details */}
                      <div className="grid grid-cols-2 gap-2 mt-4 pt-4 border-t border-border/50 text-xs">
                        <div className="bg-background/60 p-2.5 rounded-xl border border-border/40">
                          <p className="text-[11px] text-muted-foreground flex items-center gap-1">
                            <Calendar className="w-3 h-3 text-primary" /> Schedule Window
                          </p>
                          <p className="text-xs font-semibold text-foreground mt-0.5 truncate">
                            {start.toLocaleDateString([], { month: "short", day: "numeric" })} {start.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                          </p>
                        </div>
                        <div className="bg-background/60 p-2.5 rounded-xl border border-border/40">
                          <p className="text-[11px] text-muted-foreground flex items-center gap-1">
                            <Clock className="w-3 h-3 text-primary" /> Allowed Time
                          </p>
                          <p className="text-xs font-semibold text-foreground mt-0.5">
                            {formatDuration(exam.duration_seconds)}
                          </p>
                        </div>
                      </div>

                      {/* Allowed Languages */}
                      {exam.allowed_languages && exam.allowed_languages.length > 0 && (
                        <div className="flex flex-wrap gap-1 mt-3">
                          {exam.allowed_languages.map((lang) => (
                            <span
                              key={lang}
                              className="text-[10px] uppercase font-mono px-2 py-0.5 rounded-md bg-muted/60 text-muted-foreground border border-border/50"
                            >
                              {lang}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>

                    {/* Action Button */}
                    <div className="mt-5 pt-4 border-t border-border/50 flex items-center justify-between">
                      <span className="text-xs text-muted-foreground font-medium flex items-center gap-1">
                        <BookOpen className="w-3.5 h-3.5" />
                        {exam.question_count} problem{exam.question_count !== 1 ? "s" : ""}
                      </span>

                      {isCompleted ? (
                        <span className="text-xs font-semibold text-emerald-600 dark:text-emerald-400">
                          Exam Submitted ✓
                        </span>
                      ) : (canEnter || isInProgress) ? (
                        isProtected ? (
                          // PROTECTED EXAM ACTION
                          <button
                            onClick={() => handleStartProtectedExam(exam)}
                            id={`start-protected-exam-${exam.id}`}
                            className="text-xs font-bold px-5 py-2.5 rounded-xl shadow-md transition-all flex items-center gap-2 cursor-pointer bg-gradient-to-r from-violet-600 to-indigo-600 hover:from-violet-500 hover:to-indigo-500 text-white shadow-violet-900/30 group"
                          >
                            <Lock className="w-3.5 h-3.5" />
                            <span>
                              {isInProgress
                                ? "Resume Protected Exam"
                                : isEarlyLogin
                                ? "Enter Protected Lobby"
                                : "Start Protected Exam"}
                            </span>
                            <ChevronRight className="w-4 h-4 group-hover:translate-x-0.5 transition-transform" />
                          </button>
                        ) : (
                          // NORMAL EXAM ACTION (entirely in-browser)
                          <button
                            onClick={() => handleEnterExam(exam.id)}
                            id={`start-normal-exam-${exam.id}`}
                            className={cn(
                              "text-xs font-bold px-5 py-2.5 rounded-xl shadow-md transition-all flex items-center gap-2 cursor-pointer group",
                              isInProgress
                                ? "bg-emerald-600 hover:bg-emerald-500 text-white shadow-emerald-900/30"
                                : isEarlyLogin
                                ? "bg-blue-600 hover:bg-blue-500 text-white shadow-blue-900/30"
                                : "bg-primary hover:bg-primary/90 text-primary-foreground"
                            )}
                          >
                            {isInProgress ? (
                              <>
                                <Play className="w-3.5 h-3.5 fill-white" />
                                <span>Resume Examination</span>
                              </>
                            ) : isEarlyLogin ? (
                              <>
                                <CheckCircle className="w-3.5 h-3.5" />
                                <span>Enter Exam Lobby</span>
                              </>
                            ) : (
                              <span>Enter Examination</span>
                            )}
                            <ChevronRight className="w-4 h-4 group-hover:translate-x-0.5 transition-transform" />
                          </button>
                        )
                      ) : isFuture ? (
                        <span className="text-xs text-muted-foreground">
                          Login opens {loginWindowStart.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })} ({earlyBufferMinutes}m early)
                        </span>
                      ) : isPast ? (
                        // Ended exam — show View Results only when published
                        exam.result_published ? (
                          <Link
                            href="/student/results"
                            id={`view-results-${exam.id}`}
                            className="inline-flex items-center gap-1.5 text-xs font-bold px-4 py-2 rounded-xl bg-amber-500/10 text-amber-500 border border-amber-500/20 hover:bg-amber-500/20 transition-colors"
                          >
                            <Trophy className="w-3.5 h-3.5" /> View Results
                          </Link>
                        ) : (
                          <span className="text-xs text-muted-foreground italic">Results pending</span>
                        )
                      ) : (
                        <span className="text-xs text-muted-foreground">Assessment closed</span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* ── Protected Exam Launch Modal ── */}
        {protectedModalExam && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-background/80 backdrop-blur-md animate-in fade-in">
            <div className="relative w-full max-w-lg rounded-3xl border border-violet-500/30 bg-card p-6 sm:p-8 shadow-2xl space-y-6">
              {/* Close Button */}
              <button
                onClick={() => setProtectedModalExam(null)}
                className="absolute top-5 right-5 text-muted-foreground hover:text-foreground p-1 rounded-xl hover:bg-muted/60 transition-colors cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>

              {/* Modal Header */}
              <div className="flex items-center gap-3">
                <div className="w-12 h-12 rounded-2xl bg-violet-500/15 border border-violet-500/30 flex items-center justify-center text-violet-400">
                  <Lock className="w-6 h-6" />
                </div>
                <div>
                  <h3 className="text-xl font-bold tracking-tight text-foreground">
                    Launch Protected Exam
                  </h3>
                  <p className="text-xs text-muted-foreground font-mono">
                    {protectedModalExam.title} (ID #{protectedModalExam.id})
                  </p>
                </div>
              </div>

              {/* Status Message */}
              {launchLoading ? (
                <div className="py-6 flex flex-col items-center justify-center space-y-3 text-center">
                  <RefreshCw className="w-8 h-8 text-violet-400 animate-spin" />
                  <p className="text-sm font-semibold text-foreground">
                    Generating secure one-time launch ticket...
                  </p>
                  <p className="text-xs text-muted-foreground max-w-xs">
                    Establishing a cryptographic handoff session with the portal server.
                  </p>
                </div>
              ) : launchError ? (
                <div className="p-4 rounded-2xl border border-rose-500/30 bg-rose-500/10 space-y-2">
                  <div className="flex items-center gap-2 text-rose-400 font-semibold text-sm">
                    <AlertCircle className="w-4 h-4 shrink-0" />
                    <span>Launch Failed</span>
                  </div>
                  <p className="text-xs text-rose-300 leading-relaxed">
                    {launchError}
                  </p>
                  <div className="pt-2 flex items-center gap-2">
                    <button
                      onClick={handleRetryLaunch}
                      className="px-3 py-1.5 rounded-xl bg-rose-500/20 hover:bg-rose-500/30 text-rose-200 text-xs font-semibold cursor-pointer"
                    >
                      Retry Launch
                    </button>
                    <Link
                      href="/student/download-client"
                      className="px-3 py-1.5 rounded-xl bg-card border border-border/60 hover:bg-muted text-xs font-semibold text-foreground"
                    >
                      Download Client
                    </Link>
                  </div>
                </div>
              ) : (
                <div className="space-y-4">
                  <div className="p-4 rounded-2xl border border-violet-500/20 bg-violet-500/5 space-y-3 text-xs leading-relaxed text-muted-foreground">
                    <div className="flex items-center gap-2 text-foreground font-semibold">
                      <Laptop className="w-4 h-4 text-violet-400" />
                      <span>Opening Institutional Exam Client...</span>
                    </div>
                    <p>
                      Your browser has been instructed to launch the desktop application.
                      If prompted by macOS or your browser, select <strong className="text-foreground">&quot;Allow&quot;</strong> or <strong className="text-foreground">&quot;Open Institutional Exam Client&quot;</strong>.
                    </p>
                  </div>

                  {/* Fallback / Troubleshooting Section */}
                  <div className="p-4 rounded-2xl border border-border/60 bg-muted/30 space-y-3">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-foreground">
                        App not opening?
                      </span>
                      {showFallback ? (
                        <span className="text-[11px] text-amber-400 font-medium">
                          Detection timeout reached
                        </span>
                      ) : (
                        <span className="text-[11px] text-muted-foreground font-mono">
                          Checking app ({fallbackCountdown}s)...
                        </span>
                      )}
                    </div>

                    <p className="text-xs text-muted-foreground leading-relaxed">
                      If you have not installed the Exam Client on this computer, download the official macOS installer.
                    </p>

                    <div className="flex flex-col sm:flex-row items-center gap-2 pt-1">
                      <Link
                        href="/student/download-client"
                        id="modal-download-client-btn"
                        className="w-full sm:w-auto flex-1 px-4 py-2.5 rounded-xl bg-violet-600 hover:bg-violet-500 text-white font-bold text-xs flex items-center justify-center gap-2 shadow-md shadow-violet-950/20"
                      >
                        <Download className="w-4 h-4" />
                        <span>Download Exam Client (.dmg)</span>
                      </Link>

                      <button
                        onClick={handleRetryLaunch}
                        id="modal-retry-launch-btn"
                        className="w-full sm:w-auto px-4 py-2.5 rounded-xl bg-card border border-border/80 hover:bg-muted text-foreground font-semibold text-xs flex items-center justify-center gap-1.5 cursor-pointer"
                      >
                        <RefreshCw className="w-3.5 h-3.5" />
                        <span>Retry Launch</span>
                      </button>
                    </div>
                  </div>
                </div>
              )}

              {/* Footer info */}
              <div className="pt-2 border-t border-border/50 flex items-center justify-between text-[11px] text-muted-foreground">
                <span className="flex items-center gap-1">
                  <Shield className="w-3.5 h-3.5 text-primary" /> Fail-Closed Lockdown Architecture
                </span>
                <button
                  onClick={() => setProtectedModalExam(null)}
                  className="hover:text-foreground font-medium cursor-pointer"
                >
                  Cancel
                </button>
              </div>
            </div>
          </div>
        )}
    </div>
  );
}
