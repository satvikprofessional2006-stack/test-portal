"use client";

/**
 * Faculty Grading Workspace — Exam List
 *
 * Shows all exams the logged-in faculty is authorized to grade,
 * along with pending-review counts and result lock status badges.
 */

import React, { useState, useEffect, useCallback } from "react";
import Link from "next/link";
import { useAuthStore } from "@/lib/store";
import { gradingApi, GradingExam } from "@/lib/api";
import toast from "react-hot-toast";
import {
  ClipboardCheck, Search, RefreshCw, AlertTriangle, Lock, Globe,
  Users, CheckCircle2, Clock, BookOpen, ChevronRight, PenLine,
  Unlock, Shield,
} from "lucide-react";
import { cn } from "@/lib/utils";

function LockBadge({ status }: { status: GradingExam["result_lock_status"] }) {
  if (status === "published") {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border border-emerald-500/25">
        <Globe className="h-2.5 w-2.5" /> Published
      </span>
    );
  }
  if (status === "locked") {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-500/15 text-amber-600 dark:text-amber-400 border border-amber-500/25">
        <Lock className="h-2.5 w-2.5" /> Locked
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-sky-500/15 text-sky-600 dark:text-sky-400 border border-sky-500/25">
      <Unlock className="h-2.5 w-2.5" /> Open
    </span>
  );
}

export default function GradingExamListPage() {
  const { user } = useAuthStore();
  const [exams, setExams] = useState<GradingExam[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const isAdmin = user?.role === "admin";

  const fetchExams = useCallback(async () => {
    setLoading(true);
    try {
      const res = await gradingApi.examList();
      setExams((res.data as any).data ?? []);
    } catch {
      toast.error("Failed to load exams.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchExams(); }, [fetchExams]);

  const filtered = exams.filter((e) =>
    e.title.toLowerCase().includes(search.toLowerCase()) ||
    (e.subject ?? "").toLowerCase().includes(search.toLowerCase())
  );

  const totalPending = exams.reduce((sum, e) => sum + e.pending_manual_review_count, 0);

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center gap-4 justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <ClipboardCheck className="h-6 w-6 text-primary" />
            Grading Workspace
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            Review and grade student submissions for your assigned exams.
          </p>
        </div>

        <div className="flex items-center gap-2">
          {totalPending > 0 && (
            <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold bg-rose-500/15 text-rose-600 dark:text-rose-400 border border-rose-500/25 animate-pulse">
              <AlertTriangle className="h-3 w-3" />
              {totalPending} pending review{totalPending !== 1 ? "s" : ""}
            </span>
          )}
          <button
            onClick={fetchExams}
            disabled={loading}
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-card border border-border rounded-lg hover:bg-muted/50 transition-colors cursor-pointer"
          >
            <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
            Refresh
          </button>
        </div>
      </div>

      {/* Search */}
      <div className="relative">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
        <input
          id="grading-search"
          type="text"
          placeholder="Search exams or subjects..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="w-full pl-10 pr-4 py-2.5 text-sm bg-card border border-border rounded-xl focus:outline-none focus:ring-2 focus:ring-primary/30 transition"
        />
      </div>

      {/* Stats row */}
      {!loading && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {[
            { label: "Accessible Exams", value: exams.length, icon: BookOpen, color: "text-primary" },
            { label: "Total Enrollments", value: exams.reduce((s, e) => s + e.total_enrollments, 0), icon: Users, color: "text-indigo-500" },
            { label: "Completed Sessions", value: exams.reduce((s, e) => s + e.completed_sessions, 0), icon: CheckCircle2, color: "text-emerald-500" },
            { label: "Pending Reviews", value: totalPending, icon: PenLine, color: "text-rose-500" },
          ].map(({ label, value, icon: Icon, color }) => (
            <div key={label} className="bg-card/60 border border-border/50 rounded-xl p-4 flex items-center gap-3">
              <Icon className={cn("h-5 w-5 shrink-0", color)} />
              <div>
                <p className="text-xl font-bold">{value}</p>
                <p className="text-[11px] text-muted-foreground">{label}</p>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Exam cards */}
      {loading ? (
        <div className="flex items-center justify-center py-24">
          <div className="h-8 w-8 rounded-full border-2 border-primary border-t-transparent animate-spin" />
        </div>
      ) : filtered.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-24 text-center text-muted-foreground">
          <ClipboardCheck className="h-12 w-12 mb-3 opacity-30" />
          <p className="font-semibold">No accessible exams found</p>
          <p className="text-sm mt-1">You are not assigned as faculty for any published exams.</p>
        </div>
      ) : (
        <div className="space-y-3">
          {filtered.map((exam) => (
            <Link
              key={exam.id}
              href={`/admin/grading/${exam.id}`}
              className="group flex items-center justify-between gap-4 bg-card/60 border border-border/50 hover:border-primary/40 hover:bg-card rounded-xl p-4 transition-all cursor-pointer"
            >
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <h3 className="font-semibold text-sm truncate">{exam.title}</h3>
                  <LockBadge status={exam.result_lock_status} />
                  {exam.pending_manual_review_count > 0 && (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-rose-500/15 text-rose-600 dark:text-rose-400 border border-rose-500/25">
                      <PenLine className="h-2.5 w-2.5" />
                      {exam.pending_manual_review_count} to grade
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-3 mt-1.5 flex-wrap">
                  {exam.subject && (
                    <span className="text-xs text-muted-foreground">
                      <BookOpen className="h-3 w-3 inline mr-1" />
                      {exam.subject_code ? `${exam.subject_code} — ` : ""}{exam.subject}
                    </span>
                  )}
                  <span className="text-xs text-muted-foreground">
                    <Clock className="h-3 w-3 inline mr-1" />
                    {new Date(exam.scheduled_start).toLocaleDateString("en-IN", {
                      day: "numeric", month: "short", year: "numeric",
                    })}
                  </span>
                  <span className="text-xs text-muted-foreground">
                    <Users className="h-3 w-3 inline mr-1" />
                    {exam.completed_sessions}/{exam.total_enrollments} completed
                  </span>
                </div>
              </div>

              <ChevronRight className="h-4 w-4 text-muted-foreground shrink-0 group-hover:text-primary transition-colors" />
            </Link>
          ))}
        </div>
      )}

      {!isAdmin && (
        <p className="text-xs text-muted-foreground text-center pt-2 flex items-center justify-center gap-1">
          <Shield className="h-3 w-3" />
          You can only access exams for subjects assigned to you.
        </p>
      )}
    </div>
  );
}
