"use client";

import { useEffect, useState, useCallback, useMemo } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { useAuthStore } from "@/lib/store";
import { studentHistoryApi, type StudentHistoryEntry } from "@/lib/api";
import toast from "react-hot-toast";
import {
  History, ArrowLeft, AlertCircle,
  BookOpen, Calendar, Code2, ChevronDown, ChevronRight, Filter,
  CheckCircle2, XCircle, Clock, Loader2, Tag, Layers, BarChart2,
} from "lucide-react";
import { cn } from "@/lib/utils";

// ─── Constants ────────────────────────────────────────────────────────────────

const VERDICT_META: Record<string, { label: string; bg: string; text: string; border: string }> = {
  accepted:              { label: "Accepted",        bg: "bg-emerald-500/10", text: "text-emerald-600 dark:text-emerald-400", border: "border-emerald-500/20" },
  correct:               { label: "Correct",         bg: "bg-emerald-500/10", text: "text-emerald-600 dark:text-emerald-400", border: "border-emerald-500/20" },
  wrong_answer:          { label: "Wrong Answer",    bg: "bg-rose-500/10",    text: "text-rose-600 dark:text-rose-400",    border: "border-rose-500/20"    },
  incorrect:             { label: "Incorrect",       bg: "bg-rose-500/10",    text: "text-rose-600 dark:text-rose-400",    border: "border-rose-500/20"    },
  partial:               { label: "Partial",         bg: "bg-amber-500/10",   text: "text-amber-600 dark:text-amber-400",   border: "border-amber-500/20"   },
  compilation_error:     { label: "Compile Error",   bg: "bg-rose-500/10",    text: "text-rose-600 dark:text-rose-400",    border: "border-rose-500/20"    },
  runtime_error:         { label: "Runtime Error",   bg: "bg-rose-500/10",    text: "text-rose-600 dark:text-rose-400",    border: "border-rose-500/20"    },
  time_limit_exceeded:   { label: "TLE",             bg: "bg-amber-500/10",   text: "text-amber-600 dark:text-amber-400",   border: "border-amber-500/20"   },
  memory_limit_exceeded: { label: "MLE",             bg: "bg-amber-500/10",   text: "text-amber-600 dark:text-amber-400",   border: "border-amber-500/20"   },
  pending:               { label: "Pending",         bg: "bg-muted",          text: "text-muted-foreground", border: "border-border/40" },
  running:               { label: "Running",         bg: "bg-blue-500/10",    text: "text-blue-600 dark:text-blue-400",    border: "border-blue-500/20"    },
  manual_review:         { label: "Under Review",    bg: "bg-blue-500/10",    text: "text-blue-600 dark:text-blue-400",    border: "border-blue-500/20"    },
};

const QTYPE_LABEL: Record<string, string> = {
  coding:        "Coding",
  mcq_single:    "MCQ (Single)",
  mcq_multi:     "MCQ (Multiple)",
  mcq_multiple:  "MCQ (Multiple)",
  true_false:    "True / False",
  fill_blank:    "Fill in the Blank",
  numerical:     "Numerical",
  short_answer:  "Short Answer",
  long_answer:   "Long Answer",
  sql:           "SQL",
  django:        "Django",
  universal:     "Standard / Interactive",
};

const CODING_QUESTION_TYPES = new Set(["coding", "sql", "django"]);

// ─── Helpers ──────────────────────────────────────────────────────────────────

function fmtDateTime(iso: string) {
  return new Date(iso).toLocaleString([], {
    month: "short", day: "numeric", year: "numeric",
    hour: "2-digit", minute: "2-digit",
  });
}

function fmtDate(iso: string) {
  return new Date(iso).toLocaleDateString([], { month: "short", day: "numeric", year: "numeric" });
}

function VerdictChip({ verdict }: { verdict: string | null }) {
  const key = (verdict ?? "pending").toLowerCase();
  const meta = VERDICT_META[key] ?? { label: key.replace(/_/g, " "), bg: "bg-muted", text: "text-muted-foreground", border: "border-border/40" };
  return (
    <span className={cn("inline-flex items-center text-[10px] font-bold px-2 py-0.5 rounded-md border uppercase tracking-wide", meta.bg, meta.text, meta.border)}>
      {meta.label}
    </span>
  );
}

// ─── Grouped Exam Section ─────────────────────────────────────────────────────

type ExamGroup = {
  exam_id: number;
  exam_title: string;
  subject: string | null;
  scheduled_start: string;
  submissions: StudentHistoryEntry[];
};

function ExamGroup({ group, defaultOpen }: { group: ExamGroup; defaultOpen: boolean }) {
  const [open, setOpen] = useState(defaultOpen);

  const stats = useMemo(() => {
    const total = group.submissions.length;
    const correct = group.submissions.filter(s =>
      ["accepted", "correct"].includes((s.verdict ?? "").toLowerCase())
    ).length;
    const totalScore = group.submissions.reduce((acc, s) => acc + (s.score ?? 0), 0);
    const maxPossible = group.submissions.reduce((acc, s) => acc + (s.max_score ?? s.marks ?? 0), 0);
    return { total, correct, totalScore, maxPossible };
  }, [group.submissions]);

  return (
    <div className="rounded-2xl border border-border/60 bg-card/50 backdrop-blur-md overflow-hidden">
      {/* Header row */}
      <button
        onClick={() => setOpen(o => !o)}
        className="w-full flex items-center justify-between p-4 sm:p-5 text-left hover:bg-card/80 transition-colors cursor-pointer"
      >
        <div className="flex items-center gap-3 min-w-0">
          <div className="h-9 w-9 shrink-0 rounded-xl bg-primary/10 border border-primary/20 flex items-center justify-center">
            <BookOpen className="w-4 h-4 text-primary" />
          </div>
          <div className="min-w-0">
            <h3 className="text-sm font-bold text-foreground truncate">{group.exam_title}</h3>
            <div className="flex items-center gap-2 text-[11px] text-muted-foreground flex-wrap mt-0.5">
              {group.subject && <span>{group.subject}</span>}
              <span className="flex items-center gap-1">
                <Calendar className="w-3 h-3" />{fmtDate(group.scheduled_start)}
              </span>
            </div>
          </div>
        </div>
        <div className="flex items-center gap-3 shrink-0 ml-3">
          {/* Stats chips */}
          <div className="hidden sm:flex items-center gap-2 text-xs">
            <span className="text-muted-foreground">{stats.total} submission{stats.total !== 1 ? "s" : ""}</span>
            {stats.maxPossible > 0 && (
              <span className="font-semibold text-primary">
                {stats.totalScore.toFixed(1)}/{stats.maxPossible.toFixed(1)}
              </span>
            )}
          </div>
          {open ? <ChevronDown className="w-4 h-4 text-muted-foreground" /> : <ChevronRight className="w-4 h-4 text-muted-foreground" />}
        </div>
      </button>

      {/* Submissions table */}
      {open && (
        <div className="border-t border-border/50 divide-y divide-border/30">
          {group.submissions.map((sub) => (
            <div
              key={sub.submission_id}
              className="flex items-center gap-3 px-4 sm:px-5 py-3.5 hover:bg-card/70 transition-colors"
            >
              {/* Question order dot */}
              <div className="w-7 h-7 rounded-full bg-muted/60 border border-border/40 flex items-center justify-center shrink-0 text-[11px] font-mono font-bold text-muted-foreground">
                {sub.question_order}
              </div>

              {/* Question info */}
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-1.5 flex-wrap">
                  <span className="text-sm font-semibold text-foreground truncate max-w-[200px] sm:max-w-none">
                    {sub.question_title}
                  </span>
                  <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-muted/60 border border-border/40 text-muted-foreground">
                    {QTYPE_LABEL[sub.question_type] ?? sub.question_type}
                  </span>
                  {sub.language && CODING_QUESTION_TYPES.has((sub.question_type ?? "").toLowerCase()) && (
                    <span className="text-[10px] uppercase font-mono px-1.5 py-0.5 rounded bg-primary/5 border border-primary/20 text-primary/70">
                      {sub.language}
                    </span>
                  )}
                </div>
                <p className="text-[11px] text-muted-foreground mt-0.5">
                  {fmtDateTime(sub.submitted_at)}
                </p>
              </div>

              {/* Score */}
              <div className="text-right shrink-0 hidden sm:block">
                {sub.score !== null ? (
                  <div>
                    <span className="text-sm font-bold text-foreground">{sub.score}</span>
                    <span className="text-xs text-muted-foreground">/{sub.max_score ?? sub.marks}</span>
                  </div>
                ) : (
                  <span className="text-xs text-muted-foreground">—</span>
                )}
                {sub.passed_test_cases !== null && sub.total_test_cases !== null && sub.total_test_cases > 0 && (
                  <p className="text-[10px] text-muted-foreground mt-0.5">
                    {sub.passed_test_cases}/{sub.total_test_cases} tests
                  </p>
                )}
              </div>

              {/* Verdict */}
              <div className="shrink-0">
                <VerdictChip verdict={sub.verdict} />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ─── Main Page ────────────────────────────────────────────────────────────────

const VERDICT_FILTERS = [
  { value: "",              label: "All" },
  { value: "accepted",      label: "Accepted / Correct" },
  { value: "wrong_answer",  label: "Wrong / Incorrect" },
  { value: "partial",       label: "Partial" },
  { value: "compilation_error", label: "Compile Error" },
  { value: "runtime_error", label: "Runtime Error" },
  { value: "time_limit_exceeded", label: "TLE" },
];

export default function StudentHistoryPage() {
  const router = useRouter();
  const { user, hasHydrated } = useAuthStore();
  const [entries, setEntries] = useState<StudentHistoryEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [verdictFilter, setVerdictFilter] = useState("");
  const [qtypeFilter, setQtypeFilter] = useState("");
  const [showFilters, setShowFilters] = useState(false);

  // Guard
  useEffect(() => {
    if (!hasHydrated) return;
    if (!user) { router.replace("/login"); return; }
    if (user.role !== "student") { router.replace("/"); return; }
  }, [user, hasHydrated, router]);

  const loadHistory = useCallback(async (filters?: { verdict?: string; question_type?: string }) => {
    try {
      setLoading(true);
      setError("");
      const res = await studentHistoryApi.list({
        verdict: filters?.verdict || undefined,
        question_type: filters?.question_type || undefined,
      });
      setEntries(res.data?.data ?? []);
    } catch (err: any) {
      setError(err?.response?.data?.errors?.detail || "Failed to load submission history.");
      toast.error("Failed to load history.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (user?.role === "student") {
      loadHistory({ verdict: verdictFilter, question_type: qtypeFilter });
    }
  }, [user, verdictFilter, qtypeFilter, loadHistory]);

  // Group submissions by exam
  const examGroups: ExamGroup[] = useMemo(() => {
    const map = new Map<number, ExamGroup>();
    for (const entry of entries) {
      if (!map.has(entry.exam_id)) {
        map.set(entry.exam_id, {
          exam_id: entry.exam_id,
          exam_title: entry.exam_title,
          subject: entry.subject,
          scheduled_start: entry.scheduled_start,
          submissions: [],
        });
      }
      map.get(entry.exam_id)!.submissions.push(entry);
    }
    // Sort groups by most recent exam first
    return Array.from(map.values()).sort(
      (a, b) => new Date(b.scheduled_start).getTime() - new Date(a.scheduled_start).getTime()
    );
  }, [entries]);

  if (!user) return null;

  return (
    <div className="flex-1 max-w-5xl mx-auto w-full p-4 sm:p-6 lg:p-8 space-y-5">

        {/* Page heading row */}
        <div className="flex items-start justify-between gap-4">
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
                <History className="w-5 h-5 text-primary" />
                Submission History
              </h1>
              <p className="text-xs text-muted-foreground mt-0.5">
                All your exam submissions, grouped by assessment
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 mt-1">
            {!loading && entries.length > 0 && (
              <span className="text-xs text-muted-foreground font-medium hidden sm:block">
                {entries.length} submission{entries.length !== 1 ? "s" : ""}
              </span>
            )}
            <button
              onClick={() => setShowFilters(f => !f)}
              className={cn(
                "inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 rounded-xl border transition-colors cursor-pointer",
                showFilters
                  ? "bg-primary/10 text-primary border-primary/20"
                  : "text-muted-foreground border-border/40 hover:text-foreground hover:border-border"
              )}
            >
              <Filter className="w-3.5 h-3.5" /> Filter
            </button>
          </div>
        </div>

        {/* Filters bar */}
        {showFilters && (
          <div className="rounded-2xl border border-border/60 bg-card/40 backdrop-blur-md p-4 space-y-3">
            <div className="flex flex-wrap gap-3 items-center">
              {/* Verdict filter */}
              <div className="flex flex-col gap-1">
                <label className="text-[10px] font-semibold uppercase text-muted-foreground tracking-wide">Verdict</label>
                <select
                  value={verdictFilter}
                  onChange={e => setVerdictFilter(e.target.value)}
                  className="text-xs px-3 py-1.5 rounded-xl border border-border/50 bg-background text-foreground focus:outline-none focus:ring-1 focus:ring-primary cursor-pointer"
                >
                  {VERDICT_FILTERS.map(f => (
                    <option key={f.value} value={f.value}>{f.label}</option>
                  ))}
                </select>
              </div>

              {/* Question type filter */}
              <div className="flex flex-col gap-1">
                <label className="text-[10px] font-semibold uppercase text-muted-foreground tracking-wide">Type</label>
                <select
                  value={qtypeFilter}
                  onChange={e => setQtypeFilter(e.target.value)}
                  className="text-xs px-3 py-1.5 rounded-xl border border-border/50 bg-background text-foreground focus:outline-none focus:ring-1 focus:ring-primary cursor-pointer"
                >
                  <option value="">All Types</option>
                  {Object.entries(QTYPE_LABEL).map(([val, label]) => (
                    <option key={val} value={val}>{label}</option>
                  ))}
                </select>
              </div>

              {/* Reset */}
              {(verdictFilter || qtypeFilter) && (
                <button
                  onClick={() => { setVerdictFilter(""); setQtypeFilter(""); }}
                  className="self-end text-xs text-muted-foreground hover:text-foreground underline cursor-pointer"
                >
                  Clear filters
                </button>
              )}
            </div>
          </div>
        )}

        {/* Content */}
        {loading ? (
          <div className="space-y-4">
            {[...Array(3)].map((_, i) => (
              <div key={i} className="rounded-2xl border border-border/40 bg-muted/20 animate-pulse" style={{ height: 72 }} />
            ))}
          </div>
        ) : error ? (
          <div className="rounded-2xl border border-rose-500/20 bg-rose-500/5 p-8 text-center">
            <AlertCircle className="w-10 h-10 text-rose-400 mx-auto mb-3" />
            <h3 className="text-sm font-semibold text-foreground">Failed to load history</h3>
            <p className="text-xs text-muted-foreground mt-1">{error}</p>
            <button
              onClick={() => loadHistory({ verdict: verdictFilter, question_type: qtypeFilter })}
              className="mt-4 text-xs font-semibold text-primary hover:underline cursor-pointer"
            >
              Try again
            </button>
          </div>
        ) : examGroups.length === 0 ? (
          <div className="rounded-2xl border border-border/60 bg-card/30 backdrop-blur-md p-12 text-center">
            <History className="w-12 h-12 text-muted-foreground/30 mx-auto mb-3" />
            <h3 className="text-base font-semibold text-foreground">
              {verdictFilter || qtypeFilter ? "No submissions match the current filters" : "No submission history yet"}
            </h3>
            <p className="text-xs text-muted-foreground mt-1 max-w-md mx-auto">
              {verdictFilter || qtypeFilter
                ? "Try clearing your filters to see all submissions."
                : "Once you attempt an examination and submit answers, your history will appear here."}
            </p>
            {(verdictFilter || qtypeFilter) && (
              <button
                onClick={() => { setVerdictFilter(""); setQtypeFilter(""); }}
                className="mt-4 text-xs font-semibold text-primary hover:underline cursor-pointer"
              >
                Clear filters
              </button>
            )}
            {!verdictFilter && !qtypeFilter && (
              <Link
                href="/student/exams"
                className="inline-flex items-center gap-1.5 mt-5 text-xs font-semibold text-primary hover:underline"
              >
                <ArrowLeft className="w-3.5 h-3.5" /> Go to Exams
              </Link>
            )}
          </div>
        ) : (
          <div className="space-y-4">
            {examGroups.map((group, i) => (
              <ExamGroup key={group.exam_id} group={group} defaultOpen={i === 0} />
            ))}
          </div>
        )}
    </div>
  );
}
