"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  examsApi,
  sessionsApi,
  submissionsApi,
  adminStudentsApi,
  adminFacultyApi,
  securityApi,
} from "@/lib/api";
import {
  BookOpen,
  Users,
  Activity,
  BarChart3,
  Plus,
  ChevronRight,
  ShieldCheck,
  ArrowUpRight,
  GraduationCap,
  School,
  Clock,
  CheckCircle2,
  AlertTriangle,
  FileText,
} from "lucide-react";

interface DashboardStats {
  totalExams: number;
  publishedExams: number;
  draftExams: number;
  activeSessions: number;
  totalStudents: number;
  totalFaculty: number;
  totalSubmissions: number;
  pendingReview: number;
  securityEvents: number;
}

interface RecentExam {
  id: number;
  title: string;
  scheduled_start: string;
  scheduled_end: string;
  duration_seconds: number;
  is_published: boolean;
  enrollment_count: number;
  question_count?: number;
  questions?: any[];
}

export default function AdminDashboard() {
  const [stats, setStats] = useState<DashboardStats>({
    totalExams: 0,
    publishedExams: 0,
    draftExams: 0,
    activeSessions: 0,
    totalStudents: 0,
    totalFaculty: 0,
    totalSubmissions: 0,
    pendingReview: 0,
    securityEvents: 0,
  });
  const [recentExams, setRecentExams] = useState<RecentExam[]>([]);
  const [activeSessions, setActiveSessions] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      examsApi.list().catch(() => ({ data: { results: [], count: 0 } })),
      sessionsApi.activeSessions().catch(() => ({ data: { data: [], count: 0, counts: {} } })),
      submissionsApi.adminList().catch(() => ({ data: { results: [], count: 0 } })),
      adminStudentsApi.list().catch(() => ({ data: { results: [], data: [] } })),
      adminFacultyApi.list().catch(() => ({ data: { results: [], data: [] } })),
      securityApi.adminEvents({ severity: "high" }).catch(() => ({ data: { count: 0, results: [] } })),
    ]).then(([examsRes, sessionsRes, subsRes, studentsRes, facultyRes, secRes]) => {
      // Exams — API returns { count, results: [...] }
      const exams: RecentExam[] = examsRes.data?.results ?? examsRes.data?.data ?? [];
      const publishedExams = exams.filter((e) => e.is_published).length;
      const draftExams = exams.filter((e) => !e.is_published).length;
      setRecentExams(exams.slice(0, 5));

      // Active sessions — API returns { success, data: [...], count, counts: { active, submitted, ... } }
      const sessData = sessionsRes.data?.data ?? [];
      const activeCount: number =
        sessionsRes.data?.counts?.active ??
        sessionsRes.data?.count ??
        sessData.length;
      setActiveSessions(sessData.slice(0, 3));

      // Submissions — { count, results: [...] }
      const subsList: any[] = subsRes.data?.results ?? subsRes.data?.data ?? [];
      const totalSubs: number = subsRes.data?.count ?? subsList.length;
      const pendingReview = subsList.filter(
        (s) => s.verdict === "manual_review" || s.status === "pending_review"
      ).length;

      // Students — { results: [...] } (no top-level count field)
      const studentsList: any[] = studentsRes.data?.results ?? studentsRes.data?.data ?? [];
      const totalStudents: number = studentsRes.data?.count ?? studentsList.length;

      // Faculty — { results: [...] }
      const facultyList: any[] = facultyRes.data?.results ?? facultyRes.data?.data ?? [];
      const totalFaculty: number = facultyRes.data?.count ?? facultyList.length;

      // Security events
      const secCount: number =
        secRes.data?.count ?? (secRes.data?.results ?? []).length;

      setStats({
        totalExams: exams.length,
        publishedExams,
        draftExams,
        activeSessions: activeCount,
        totalStudents,
        totalFaculty,
        totalSubmissions: totalSubs,
        pendingReview,
        securityEvents: secCount,
      });
    }).finally(() => setLoading(false));
  }, []);

  const topStatCards = [
    {
      label: "Active Sessions",
      value: stats.activeSessions,
      sub: "Candidates live right now",
      icon: Activity,
      href: "/admin/sessions",
      accent: "emerald",
    },
    {
      label: "Total Students",
      value: stats.totalStudents,
      sub: "Enrolled in the system",
      icon: GraduationCap,
      href: "/admin/students",
      accent: "blue",
    },
    {
      label: "Total Faculty",
      value: stats.totalFaculty,
      sub: "Active instructors",
      icon: School,
      href: "/admin/faculty",
      accent: "violet",
    },
    {
      label: "Submissions",
      value: stats.totalSubmissions,
      sub: `${stats.pendingReview > 0 ? `${stats.pendingReview} pending review` : "All graded"}`,
      icon: BarChart3,
      href: "/admin/submissions",
      accent: "amber",
    },
  ];

  const accentClasses: Record<string, { bg: string; icon: string; dot: string }> = {
    emerald: {
      bg: "bg-emerald-500/10 group-hover:bg-emerald-500/20",
      icon: "text-emerald-400",
      dot: "bg-emerald-400",
    },
    blue: {
      bg: "bg-blue-500/10 group-hover:bg-blue-500/20",
      icon: "text-blue-400",
      dot: "bg-blue-400",
    },
    violet: {
      bg: "bg-violet-500/10 group-hover:bg-violet-500/20",
      icon: "text-violet-400",
      dot: "bg-violet-400",
    },
    amber: {
      bg: "bg-amber-500/10 group-hover:bg-amber-500/20",
      icon: "text-amber-400",
      dot: "bg-amber-400",
    },
  };

  return (
    <div className="max-w-6xl mx-auto space-y-7">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-foreground">
            Overview
          </h1>
          <p className="text-xs sm:text-sm text-muted-foreground mt-1">
            Examination activity, candidate sessions, and system health.
          </p>
        </div>
        <Link
          href="/admin/exams/new"
          className="inline-flex items-center gap-2 bg-primary hover:bg-primary/90 text-primary-foreground text-xs font-semibold px-4 py-2.5 rounded-xl transition-all shadow-md w-fit"
        >
          <Plus className="w-4 h-4" /> Create Exam
        </Link>
      </div>

      {/* Exam Summary Banner */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        {[
          {
            label: "Total Exams",
            value: stats.totalExams,
            icon: BookOpen,
            href: "/admin/exams",
            sub: "All exam papers",
          },
          {
            label: "Published",
            value: stats.publishedExams,
            icon: CheckCircle2,
            href: "/admin/exams",
            sub: "Live / visible to students",
          },
          {
            label: "Drafts",
            value: stats.draftExams,
            icon: FileText,
            href: "/admin/exams",
            sub: "Unpublished papers",
          },
        ].map((item) => {
          const Icon = item.icon;
          return (
            <Link
              key={item.label}
              href={item.href}
              className="border border-border/60 bg-card/50 hover:bg-card/80 hover:border-primary/40 backdrop-blur-md rounded-2xl p-5 flex items-center gap-4 transition-all group"
            >
              <div className="p-3 rounded-xl bg-primary/10 group-hover:bg-primary/20 transition-colors shrink-0">
                <Icon className="h-5 w-5 text-primary" />
              </div>
              <div className="min-w-0">
                <p className="text-xs text-muted-foreground/80 font-medium">{item.label}</p>
                <p className="text-2xl font-bold tracking-tight text-foreground mt-0.5">
                  {loading ? "—" : item.value}
                </p>
                <p className="text-[11px] text-muted-foreground/60 mt-0.5">{item.sub}</p>
              </div>
              <ArrowUpRight className="h-4 w-4 text-muted-foreground/40 group-hover:text-primary ml-auto shrink-0 transition-colors" />
            </Link>
          );
        })}
      </div>

      {/* 4 Stat Cards */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {topStatCards.map((item) => {
          const Icon = item.icon;
          const ac = accentClasses[item.accent];
          return (
            <Link
              key={item.label}
              href={item.href}
              className="border border-border/60 bg-card/50 hover:bg-card/80 hover:border-primary/40 backdrop-blur-md rounded-2xl shadow-xs p-5 flex items-center justify-between transition-all group cursor-pointer"
            >
              <div className="flex items-center gap-4">
                <div className={`p-3 rounded-xl shrink-0 ${ac.bg} transition-colors`}>
                  <Icon className={`h-5 w-5 ${ac.icon}`} />
                </div>
                <div>
                  <p className="text-xs text-muted-foreground/80 font-medium">{item.label}</p>
                  <p className="text-2xl font-bold tracking-tight text-foreground mt-0.5">
                    {loading ? "—" : item.value}
                  </p>
                  <p className="text-[11px] text-muted-foreground/60 mt-0.5">{item.sub}</p>
                </div>
              </div>
              <ArrowUpRight className="h-4 w-4 text-muted-foreground/40 group-hover:text-primary group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-all shrink-0" />
            </Link>
          );
        })}
      </div>

      {/* Bottom: Recent Exams + Active Sessions (side by side) */}
      <div className="grid gap-5 lg:grid-cols-5">
        {/* Recent Exams — 3 cols */}
        <div className="lg:col-span-3 border border-border/60 bg-card/40 backdrop-blur-md rounded-2xl overflow-hidden shadow-xs">
          <div className="flex items-center justify-between px-6 py-4 border-b border-border/60">
            <div>
              <h2 className="text-base font-bold tracking-tight text-foreground">
                Recent Examinations
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                Latest exam papers and their status.
              </p>
            </div>
            <Link
              href="/admin/exams"
              className="text-xs font-semibold text-primary hover:text-primary/80 transition-colors flex items-center gap-1"
            >
              View all →
            </Link>
          </div>

          {loading ? (
            <div className="p-6 space-y-3">
              {[...Array(3)].map((_, i) => (
                <div key={i} className="h-14 rounded-xl bg-muted/40 animate-pulse" />
              ))}
            </div>
          ) : recentExams.length === 0 ? (
            <div className="p-12 text-center">
              <BookOpen className="w-10 h-10 text-muted-foreground/40 mx-auto mb-2" />
              <p className="text-sm font-medium text-foreground">No examinations yet</p>
              <p className="text-xs text-muted-foreground mt-1">
                Create an exam paper to get started.
              </p>
              <Link
                href="/admin/exams/new"
                className="inline-flex items-center gap-2 mt-4 px-4 py-2 rounded-xl text-xs font-semibold bg-primary text-primary-foreground hover:bg-primary/90 transition-all shadow-sm"
              >
                <Plus className="w-3.5 h-3.5" /> Create Exam
              </Link>
            </div>
          ) : (
            <div className="divide-y divide-border/60">
              {recentExams.map((exam) => {
                const start = new Date(exam.scheduled_start);
                const end = new Date(exam.scheduled_end);
                const now = new Date();
                const isLive = start <= now && now <= end && exam.is_published;
                const isUpcoming = start > now && exam.is_published;
                const questionCount = exam.questions?.length ?? exam.question_count ?? 0;

                return (
                  <Link
                    key={exam.id}
                    href={`/admin/exams/${exam.id}`}
                    className="flex items-center px-6 py-4 hover:bg-primary/5 transition-colors group cursor-pointer"
                  >
                    <div className="flex-1 min-w-0 pr-4">
                      <div className="flex items-center gap-2 flex-wrap">
                        <p className="text-sm font-semibold text-foreground group-hover:text-primary transition-colors truncate">
                          {exam.title}
                        </p>
                        {isLive && (
                          <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-400 border border-emerald-500/20 font-semibold flex items-center gap-1 shrink-0">
                            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                            Live
                          </span>
                        )}
                        {isUpcoming && (
                          <span className="text-[10px] px-2 py-0.5 rounded-full bg-blue-500/15 text-blue-400 border border-blue-500/20 font-semibold shrink-0">
                            Upcoming
                          </span>
                        )}
                        {!exam.is_published && (
                          <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-500/15 text-slate-400 border border-slate-500/20 font-semibold shrink-0">
                            Draft
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-muted-foreground mt-1 flex items-center gap-2 flex-wrap">
                        <span className="flex items-center gap-1">
                          <Clock className="w-3 h-3" />
                          {Math.round(exam.duration_seconds / 60)} mins
                        </span>
                        <span>•</span>
                        <span>{start.toLocaleDateString([], { month: "short", day: "numeric", year: "2-digit" })}</span>
                        <span>•</span>
                        <span>{exam.enrollment_count ?? 0} enrolled</span>
                        {questionCount > 0 && (
                          <>
                            <span>•</span>
                            <span>{questionCount} Qs</span>
                          </>
                        )}
                      </p>
                    </div>
                    <ChevronRight className="w-4 h-4 text-muted-foreground/60 group-hover:text-primary transition-colors shrink-0" />
                  </Link>
                );
              })}
            </div>
          )}
        </div>

        {/* Active Sessions — 2 cols */}
        <div className="lg:col-span-2 border border-border/60 bg-card/40 backdrop-blur-md rounded-2xl overflow-hidden shadow-xs">
          <div className="flex items-center justify-between px-5 py-4 border-b border-border/60">
            <div>
              <h2 className="text-base font-bold tracking-tight text-foreground flex items-center gap-2">
                Active Sessions
                {!loading && stats.activeSessions > 0 && (
                  <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                )}
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                {loading ? "—" : `${stats.activeSessions} candidate${stats.activeSessions !== 1 ? "s" : ""} live`}
              </p>
            </div>
            <Link
              href="/admin/sessions"
              className="text-xs font-semibold text-primary hover:text-primary/80 transition-colors"
            >
              All →
            </Link>
          </div>

          {loading ? (
            <div className="p-5 space-y-3">
              {[...Array(3)].map((_, i) => (
                <div key={i} className="h-12 rounded-xl bg-muted/40 animate-pulse" />
              ))}
            </div>
          ) : activeSessions.length === 0 ? (
            <div className="p-10 text-center">
              <Activity className="w-8 h-8 text-muted-foreground/30 mx-auto mb-2" />
              <p className="text-sm font-medium text-foreground">No active sessions</p>
              <p className="text-xs text-muted-foreground mt-1">
                Sessions will appear here when students enter an exam.
              </p>
            </div>
          ) : (
            <div className="divide-y divide-border/60">
              {activeSessions.map((session: any) => (
                <Link
                  key={session.session_id}
                  href="/admin/sessions"
                  className="flex items-start gap-3 px-5 py-3.5 hover:bg-primary/5 transition-colors group cursor-pointer"
                >
                  <div className="w-7 h-7 rounded-full bg-emerald-500/15 flex items-center justify-center shrink-0 mt-0.5">
                    <Users className="w-3.5 h-3.5 text-emerald-400" />
                  </div>
                  <div className="flex-1 min-w-0">
                    <p className="text-xs font-semibold text-foreground truncate">
                      {session.student_name}
                    </p>
                    <p className="text-[11px] text-muted-foreground truncate mt-0.5">
                      {session.exam_title}
                    </p>
                    {session.is_flagged && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-red-500/15 text-red-400 border border-red-500/20 font-semibold mt-1 inline-block">
                        ⚠ Flagged
                      </span>
                    )}
                  </div>
                  <div className="text-right shrink-0">
                    <p className="text-[10px] text-muted-foreground/60">
                      {session.submissions_count ?? 0} sub
                    </p>
                    {session.violation_count > 0 && (
                      <p className="text-[10px] text-amber-400 mt-0.5">
                        {session.violation_count} violations
                      </p>
                    )}
                  </div>
                </Link>
              ))}
              {stats.activeSessions > 3 && (
                <Link
                  href="/admin/sessions"
                  className="flex items-center justify-center gap-1 px-5 py-3 text-xs font-semibold text-primary hover:text-primary/80 transition-colors"
                >
                  +{stats.activeSessions - 3} more sessions <ChevronRight className="w-3 h-3" />
                </Link>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Alert bar if pending review or security events */}
      {!loading && (stats.pendingReview > 0 || stats.securityEvents > 0) && (
        <div className="flex flex-col sm:flex-row gap-3">
          {stats.pendingReview > 0 && (
            <Link
              href="/admin/submissions"
              className="flex-1 flex items-center gap-3 border border-amber-500/30 bg-amber-500/5 hover:bg-amber-500/10 rounded-2xl px-5 py-4 transition-colors group"
            >
              <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0" />
              <div className="flex-1 min-w-0">
                <p className="text-sm font-semibold text-foreground">
                  {stats.pendingReview} submission{stats.pendingReview !== 1 ? "s" : ""} pending manual review
                </p>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Long-answer questions awaiting faculty grading.
                </p>
              </div>
              <ChevronRight className="w-4 h-4 text-amber-400 group-hover:translate-x-0.5 transition-transform shrink-0" />
            </Link>
          )}
          {stats.securityEvents > 0 && (
            <Link
              href="/admin/security"
              className="flex-1 flex items-center gap-3 border border-red-500/30 bg-red-500/5 hover:bg-red-500/10 rounded-2xl px-5 py-4 transition-colors group"
            >
              <ShieldCheck className="w-5 h-5 text-red-400 shrink-0" />
              <div className="flex-1 min-w-0">
                <p className="text-sm font-semibold text-foreground">
                  {stats.securityEvents} high-severity security event{stats.securityEvents !== 1 ? "s" : ""}
                </p>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Proctoring alerts requiring attention.
                </p>
              </div>
              <ChevronRight className="w-4 h-4 text-red-400 group-hover:translate-x-0.5 transition-transform shrink-0" />
            </Link>
          )}
        </div>
      )}
    </div>
  );
}
