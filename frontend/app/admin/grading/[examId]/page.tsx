"use client";

/**
 * Faculty Grading Workspace — Student Result List for an Exam
 *
 * Lists all students whose results the faculty is authorized to access.
 * Shows final score, completion status, and pending-review flag.
 * Admin sees result lock controls here.
 */

import React, { useState, useEffect, useCallback } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useAuthStore } from "@/lib/store";
import { gradingApi, GradingStudentResult } from "@/lib/api";
import toast from "react-hot-toast";
import {
  ClipboardCheck, ArrowLeft, Search, RefreshCw, User, PenLine,
  CheckCircle2, AlertTriangle, Lock, Globe, Unlock, ChevronRight,
  ShieldAlert, Users, Trophy,
} from "lucide-react";
import { cn } from "@/lib/utils";

type SortKey = "name" | "score" | "pending";

function formatScore(val: number | string | null | undefined, decimals = 1): string {
  if (val === null || val === undefined || val === "") return "—";
  const num = typeof val === "number" ? val : parseFloat(String(val));
  return isNaN(num) ? "—" : num.toFixed(decimals);
}

function StatusBadge({ status }: { status: string }) {
  const map: Record<string, { label: string; cls: string }> = {
    completed:      { label: "Completed",    cls: "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/25" },
    started:        { label: "In Progress",  cls: "bg-sky-500/15 text-sky-600 dark:text-sky-400 border-sky-500/25" },
    enrolled:       { label: "Not Started",  cls: "bg-slate-400/15 text-slate-500 border-slate-400/25" },
    disqualified:   { label: "Disqualified", cls: "bg-rose-500/15 text-rose-600 dark:text-rose-400 border-rose-500/25" },
  };
  const { label, cls } = map[status] ?? { label: status, cls: "bg-muted text-muted-foreground border-border" };
  return (
    <span className={cn("inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold border", cls)}>
      {label}
    </span>
  );
}

export default function GradingStudentListPage() {
  const { examId } = useParams<{ examId: string }>();
  const router = useRouter();
  const { user } = useAuthStore();
  const isAdmin = user?.role === "admin";

  const [students, setStudents] = useState<GradingStudentResult[]>([]);
  const [examInfo, setExamInfo] = useState<{ title: string; lockStatus: string } | null>(null);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [filterPending, setFilterPending] = useState(false);
  const [selectedSection, setSelectedSection] = useState<string>("all");
  const [sortKey, setSortKey] = useState<SortKey>("name");
  const [sortAsc, setSortAsc] = useState(true);
  const [lockLoading, setLockLoading] = useState(false);

  const eid = Number(examId);

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const [listRes, lockRes] = await Promise.allSettled([
        gradingApi.examResults(eid),
        gradingApi.getLockStatus(eid),
      ]);
      if (listRes.status === "fulfilled") {
        const data = (listRes.value.data as any).data ?? [];
        setStudents(data);
      } else {
        toast.error("Failed to load student results.");
      }
      if (lockRes.status === "fulfilled") {
        const lockData = (lockRes.value.data as any).data;
        const status = lockData?.is_published ? "published" : lockData?.is_locked ? "locked" : "open";
        const examsList = await gradingApi.examList();
        const exam = ((examsList.data as any).data ?? []).find((e: any) => e.id === eid);
        setExamInfo({ title: exam?.title ?? `Exam #${eid}`, lockStatus: status });
      }
    } finally {
      setLoading(false);
    }
  }, [eid]);

  useEffect(() => { fetchData(); }, [fetchData]);

  const handleLockAction = async (action: "lock" | "unlock" | "publish") => {
    const reasons: Record<string, string> = {
      lock: "Results finalized by admin.",
      unlock: "",
      publish: "Results published to students.",
    };
    setLockLoading(true);
    try {
      await gradingApi.setLockStatus(eid, action, reasons[action]);
      toast.success(`Results ${action === "lock" ? "locked" : action === "unlock" ? "unlocked" : "published"} successfully.`);
      fetchData();
    } catch {
      toast.error("Lock action failed.");
    } finally {
      setLockLoading(false);
    }
  };

  // Extract distinct authorized sections returned by the server-scoped API
  const availableSections = Array.from(new Set(students.map((s) => s.section).filter(Boolean))) as string[];

  // Filter + sort
  let filtered = students.filter((s) => {
    const term = search.toLowerCase();
    const matchSearch = s.student_name.toLowerCase().includes(term) ||
      s.student_email.toLowerCase().includes(term) ||
      s.roll_number.toLowerCase().includes(term);
    const matchPending = !filterPending || s.has_pending_manual_review;
    const matchSection = selectedSection === "all" || (s.section && s.section.toLowerCase() === selectedSection.toLowerCase());
    return matchSearch && matchPending && matchSection;
  });

  filtered = [...filtered].sort((a, b) => {
    let cmp = 0;
    if (sortKey === "name") cmp = a.student_name.localeCompare(b.student_name);
    else if (sortKey === "score") cmp = (a.final_score ?? -1) - (b.final_score ?? -1);
    else if (sortKey === "pending") cmp = (b.has_pending_manual_review ? 1 : 0) - (a.has_pending_manual_review ? 1 : 0);
    return sortAsc ? cmp : -cmp;
  });

  const pendingCount = students.filter((s) => s.has_pending_manual_review).length;
  const avgScore = students.length > 0
    ? students.filter((s) => s.final_score !== null && s.final_score !== undefined).reduce((sum, s) => sum + (Number(s.final_score) || 0), 0) /
      Math.max(1, students.filter((s) => s.final_score !== null && s.final_score !== undefined).length)
    : 0;

  const maxScore = students[0]?.max_score ?? 0;

  const toggle = (key: SortKey) => {
    if (sortKey === key) setSortAsc(!sortAsc);
    else { setSortKey(key); setSortAsc(true); }
  };

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      {/* Breadcrumb */}
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Link href="/admin/grading" className="hover:text-foreground transition-colors flex items-center gap-1">
          <ArrowLeft className="h-3.5 w-3.5" /> Grading Workspace
        </Link>
        <span>/</span>
        <span className="text-foreground font-medium truncate">{examInfo?.title ?? `Exam #${eid}`}</span>
      </div>

      {/* Header + Lock controls */}
      <div className="flex flex-col md:flex-row md:items-start gap-4 justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight flex items-center gap-2">
            <ClipboardCheck className="h-5 w-5 text-primary" />
            {examInfo?.title ?? `Exam #${eid}`}
          </h1>
          <p className="text-sm text-muted-foreground mt-1 flex items-center gap-2 flex-wrap">
            <span>Review and grade student submissions.</span>
            {availableSections.length > 0 && (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-semibold bg-primary/10 text-primary border border-primary/20">
                {availableSections.length === 1 ? `Section ${availableSections[0]}` : `Sections: ${availableSections.join(", ")}`}
              </span>
            )}
          </p>
        </div>

        {isAdmin && examInfo && (
          <div className="flex items-center gap-2 flex-wrap">
            {examInfo.lockStatus === "open" && (
              <>
                <button
                  onClick={() => handleLockAction("lock")}
                  disabled={lockLoading}
                  className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-amber-500/15 text-amber-700 dark:text-amber-400 border border-amber-500/30 rounded-lg hover:bg-amber-500/25 transition-colors cursor-pointer"
                >
                  <Lock className="h-3.5 w-3.5" /> Lock Results
                </button>
                <button
                  onClick={() => handleLockAction("publish")}
                  disabled={lockLoading}
                  className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-emerald-500/15 text-emerald-700 dark:text-emerald-400 border border-emerald-500/30 rounded-lg hover:bg-emerald-500/25 transition-colors cursor-pointer"
                >
                  <Globe className="h-3.5 w-3.5" /> Publish Results
                </button>
              </>
            )}
            {examInfo.lockStatus === "locked" && (
              <button
                onClick={() => handleLockAction("unlock")}
                disabled={lockLoading}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-sky-500/15 text-sky-700 dark:text-sky-400 border border-sky-500/30 rounded-lg hover:bg-sky-500/25 transition-colors cursor-pointer"
              >
                <Unlock className="h-3.5 w-3.5" /> Unlock Results
              </button>
            )}
            {examInfo.lockStatus === "published" && (
              <span className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-emerald-500/10 text-emerald-600 border border-emerald-500/20 rounded-lg">
                <Globe className="h-3.5 w-3.5" /> Results Published
              </span>
            )}
          </div>
        )}

        {!isAdmin && examInfo?.lockStatus === "locked" && (
          <div className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-amber-500/10 text-amber-700 dark:text-amber-400 border border-amber-500/20 rounded-lg">
            <Lock className="h-3.5 w-3.5" /> Results Locked by Admin
          </div>
        )}
      </div>

      {/* Stats */}
      {!loading && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {[
            { label: "Students", value: students.length, icon: Users, color: "text-primary" },
            { label: "Avg Score", value: `${avgScore.toFixed(1)}/${maxScore}`, icon: Trophy, color: "text-amber-500" },
            { label: "Pending Review", value: pendingCount, icon: PenLine, color: "text-rose-500" },
            {
              label: "Completed",
              value: students.filter((s) => s.status === "completed").length,
              icon: CheckCircle2, color: "text-emerald-500",
            },
          ].map(({ label, value, icon: Icon, color }) => (
            <div key={label} className="bg-card/60 border border-border/50 rounded-xl p-3.5 flex items-center gap-3">
              <Icon className={cn("h-5 w-5 shrink-0", color)} />
              <div>
                <p className="text-lg font-bold">{value}</p>
                <p className="text-[11px] text-muted-foreground">{label}</p>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Filter bar */}
      <div className="flex flex-col sm:flex-row gap-2">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
          <input
            id="student-search"
            type="text"
            placeholder="Search by name, email or roll number..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-10 pr-4 py-2.5 text-sm bg-card border border-border rounded-xl focus:outline-none focus:ring-2 focus:ring-primary/30 transition"
          />
        </div>
        {availableSections.length > 1 && (
          <div className="flex items-center gap-1 bg-card border border-border rounded-xl p-1 shrink-0 overflow-x-auto">
            <button
              onClick={() => setSelectedSection("all")}
              className={cn(
                "px-2.5 py-1 text-xs font-semibold rounded-lg transition-colors cursor-pointer whitespace-nowrap",
                selectedSection === "all" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
              )}
            >
              All Sections
            </button>
            {availableSections.map((sec) => (
              <button
                key={sec}
                onClick={() => setSelectedSection(sec)}
                className={cn(
                  "px-2.5 py-1 text-xs font-semibold rounded-lg transition-colors cursor-pointer whitespace-nowrap",
                  selectedSection.toLowerCase() === sec.toLowerCase() ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
                )}
              >
                Sec {sec}
              </button>
            ))}
          </div>
        )}
        <button
          onClick={() => setFilterPending(!filterPending)}
          className={cn(
            "flex items-center gap-1.5 px-4 py-2.5 text-xs font-semibold border rounded-xl transition-colors cursor-pointer shrink-0",
            filterPending
              ? "bg-rose-500/15 text-rose-700 dark:text-rose-400 border-rose-500/30"
              : "bg-card border-border text-muted-foreground hover:text-foreground"
          )}
        >
          <AlertTriangle className="h-3.5 w-3.5" />
          {filterPending ? "Showing Pending Only" : "Show Pending Only"}
        </button>
        <button
          onClick={fetchData}
          disabled={loading}
          className="flex items-center gap-1.5 px-3 py-2 text-xs font-medium bg-card border border-border rounded-xl hover:bg-muted/50 transition-colors cursor-pointer"
        >
          <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
          Refresh
        </button>
      </div>

      {/* Table header */}
      {!loading && filtered.length > 0 && (
        <div className="bg-card/30 border border-border/50 rounded-xl overflow-hidden">
          <div className="grid grid-cols-12 gap-2 px-4 py-2.5 text-[10px] font-bold uppercase tracking-widest text-muted-foreground border-b border-border/40">
            <button onClick={() => toggle("name")} className="col-span-3 text-left flex items-center gap-1 cursor-pointer hover:text-foreground transition-colors">
              Student {sortKey === "name" ? (sortAsc ? "↑" : "↓") : ""}
            </button>
            <span className="col-span-2 text-left">Roll No</span>
            <span className="col-span-2 text-left">Status</span>
            <button onClick={() => toggle("score")} className="col-span-2 text-left flex items-center gap-1 cursor-pointer hover:text-foreground transition-colors">
              Score {sortKey === "score" ? (sortAsc ? "↑" : "↓") : ""}
            </button>
            <button onClick={() => toggle("pending")} className="col-span-2 text-left flex items-center gap-1 cursor-pointer hover:text-foreground transition-colors">
              Review {sortKey === "pending" ? (sortAsc ? "↑" : "↓") : ""}
            </button>
            <span className="col-span-1 text-right">Action</span>
          </div>

          {filtered.map((s) => (
            <Link
              key={s.enrollment_id}
              href={`/admin/grading/${eid}/student/${s.enrollment_id}`}
              className="group grid grid-cols-12 gap-2 px-4 py-3 border-b border-border/20 last:border-0 hover:bg-card/60 transition-colors items-center cursor-pointer"
            >
              {/* Student info */}
              <div className="col-span-3 min-w-0">
                <div className="flex items-center gap-1.5">
                  <p className="text-sm font-semibold truncate">{s.student_name}</p>
                  {s.section && (
                    <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-primary/10 text-primary border border-primary/20 shrink-0">
                      Sec {s.section}
                    </span>
                  )}
                </div>
                <p className="text-xs text-muted-foreground truncate">{s.student_email}</p>
              </div>

              {/* Roll */}
              <div className="col-span-2">
                <span className="text-xs font-mono text-muted-foreground">{s.roll_number || "—"}</span>
              </div>

              {/* Status */}
              <div className="col-span-2">
                <StatusBadge status={s.status} />
              </div>

              {/* Score */}
              <div className="col-span-2">
                {s.final_score !== null && s.final_score !== undefined ? (
                  <div>
                    <span className="text-sm font-bold">{formatScore(s.final_score)}</span>
                    <span className="text-xs text-muted-foreground">/{s.max_score}</span>
                    <div className="mt-1 h-1 bg-border rounded-full w-20 overflow-hidden">
                      <div
                        className="h-full bg-primary rounded-full transition-all"
                        style={{ width: `${Math.min(100, ((Number(s.final_score) || 0) / (Number(s.max_score) || 1)) * 100)}%` }}
                      />
                    </div>
                  </div>
                ) : (
                  <span className="text-xs text-muted-foreground">—</span>
                )}
              </div>

              {/* Review indicator */}
              <div className="col-span-2">
                {s.has_pending_manual_review ? (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-rose-500/15 text-rose-600 dark:text-rose-400 border border-rose-500/25">
                    <PenLine className="h-2.5 w-2.5" /> Needs Grade
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20">
                    <CheckCircle2 className="h-2.5 w-2.5" /> Done
                  </span>
                )}
              </div>

              {/* Action */}
              <div className="col-span-1 flex justify-end">
                <ChevronRight className="h-4 w-4 text-muted-foreground group-hover:text-primary transition-colors" />
              </div>
            </Link>
          ))}
        </div>
      )}

      {loading && (
        <div className="flex items-center justify-center py-24">
          <div className="h-8 w-8 rounded-full border-2 border-primary border-t-transparent animate-spin" />
        </div>
      )}

      {!loading && filtered.length === 0 && (
        <div className="flex flex-col items-center justify-center py-24 text-center text-muted-foreground">
          <Users className="h-12 w-12 mb-3 opacity-30" />
          <p className="font-semibold">No students found</p>
          {search || filterPending ? (
            <p className="text-sm mt-1">Try clearing your filters.</p>
          ) : (
            <p className="text-sm mt-1">No students are enrolled in this exam for your cohort.</p>
          )}
        </div>
      )}
    </div>
  );
}
