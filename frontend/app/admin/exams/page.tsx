"use client";

import { useEffect, useState, useCallback } from "react";
import Link from "next/link";
import { examsApi } from "@/lib/api";
import toast from "react-hot-toast";
import ConfirmModal, { type ConfirmModalState } from "@/components/ConfirmModal";
import {
  BookOpen, Plus, Search, Calendar, Clock,
  CheckCircle2, XCircle, Trash2, Edit3, Users, ChevronRight,
  Filter, PlayCircle, Archive, RotateCcw, CalendarDays, ExternalLink
} from "lucide-react";

interface Exam {
  id: number;
  title: string;
  description: string;
  scheduled_start: string;
  scheduled_end: string;
  duration_seconds: number;
  allowed_languages: string[];
  is_published: boolean;
  is_archived: boolean;
  status?: "draft" | "upcoming" | "live" | "ended";
  status_display?: string;
  questions?: any[];
  enrollment_count?: number;
}

export default function AdminExamsPage() {
  const [exams, setExams] = useState<Exam[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<"all" | "live" | "upcoming" | "ended" | "draft" | "archived">("all");
  
  // Date filtering state
  const [datePreset, setDatePreset] = useState<"all" | "today" | "tomorrow" | "this_week" | "this_month" | "custom" | "range">("all");
  const [customDate, setCustomDate] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");

  const [actionLoadingId, setActionLoadingId] = useState<number | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [confirmModal, setConfirmModal] = useState<ConfirmModalState | null>(null);

  const fetchExams = useCallback(async () => {
    try {
      setLoading(true);
      const params: Record<string, any> = {};

      if (search.trim()) {
        params.search = search.trim();
      }

      if (filter === "archived") {
        params.status = "archived";
      } else if (filter !== "all") {
        params.status = filter;
      }

      if (datePreset !== "all") {
        if (datePreset === "custom" && customDate) {
          params.date = customDate;
        } else if (datePreset === "range" && (dateFrom || dateTo)) {
          if (dateFrom) params.date_from = dateFrom;
          if (dateTo) params.date_to = dateTo;
        } else if (datePreset !== "custom" && datePreset !== "range") {
          params.date_preset = datePreset;
        }
      }

      const res = await examsApi.list(params);
      const list = res.data?.data || res.data?.results || (Array.isArray(res.data) ? res.data : []);
      setExams(Array.isArray(list) ? list : []);
    } catch (err: any) {
      toast.error(err.response?.data?.errors?.detail || "Failed to load exams");
    } finally {
      setLoading(false);
    }
  }, [search, filter, datePreset, customDate, dateFrom, dateTo]);

  useEffect(() => {
    const timer = setTimeout(() => {
      fetchExams();
    }, 250);
    return () => clearTimeout(timer);
  }, [fetchExams]);

  const handleArchive = async (exam: Exam) => {
    try {
      setActionLoadingId(exam.id);
      await examsApi.archive(exam.id);
      toast.success("Examination archived successfully");
      fetchExams();
    } catch (err: any) {
      const detail = err.response?.data?.errors?.detail || err.response?.data?.detail || "Failed to archive examination";
      toast.error(detail);
    } finally {
      setActionLoadingId(null);
    }
  };

  const handleRestore = async (exam: Exam) => {
    try {
      setActionLoadingId(exam.id);
      await examsApi.restore(exam.id);
      toast.success("Examination restored to active list");
      fetchExams();
    } catch (err: any) {
      const detail = err.response?.data?.errors?.detail || err.response?.data?.detail || "Failed to restore examination";
      toast.error(detail);
    } finally {
      setActionLoadingId(null);
    }
  };

  const handleDelete = (exam: Exam) => {
    if (exam.is_published) {
      toast.error("Published examinations cannot be deleted. Please unpublish the examination first.");
      return;
    }
    setConfirmModal({
      title: "Delete Examination",
      message: `Are you sure you want to delete "${exam.title}"? This action cannot be undone.`,
      confirmLabel: "Delete Exam",
      variant: "danger",
      onConfirm: async () => {
        try {
          setDeletingId(exam.id);
          await examsApi.delete(exam.id);
          toast.success("Exam deleted successfully");
          setExams((prev) => prev.filter((e) => e.id !== exam.id));
        } catch (err: any) {
          const errDetail =
            err.response?.data?.errors?.detail ||
            err.response?.data?.detail ||
            (typeof err.response?.data?.errors === "string" ? err.response?.data?.errors : null) ||
            "Failed to delete exam";
          toast.error(errDetail);
        } finally {
          setDeletingId(null);
        }
      },
    });
  };

  const handleTogglePublish = async (exam: Exam) => {
    if (!exam.is_published && (!exam.questions || exam.questions.length === 0)) {
      toast.error("Cannot publish an examination with 0 questions. Please add questions first.");
      return;
    }
    try {
      const updatedStatus = !exam.is_published;
      await examsApi.update(exam.id, { is_published: updatedStatus });
      toast.success(updatedStatus ? "Exam published!" : "Exam unpublished (draft)");
      setExams((prev) =>
        prev.map((e) => (e.id === exam.id ? { ...e, is_published: updatedStatus } : e))
      );
    } catch (err: any) {
      const errs = err.response?.data?.errors;
      const errorMsg =
        errs?.detail ||
        errs?.is_published ||
        (typeof errs === "object"
          ? Object.entries(errs).map(([k, v]) => `${Array.isArray(v) ? v.join(", ") : v}`).join("; ")
          : "Failed to update status");
      toast.error(errorMsg);
    }
  };

  const getStatus = (exam: Exam) => {
    if (!exam.is_published) return { label: "Draft", color: "text-amber-400 bg-amber-500/10 border-amber-500/30 font-medium" };
    const now = new Date();
    const start = new Date(exam.scheduled_start);
    const end = new Date(exam.scheduled_end);
    if (now < start) return { label: "Upcoming", color: "text-blue-400 bg-blue-900/30 border-blue-700/50" };
    if (now >= start && now <= end) return { label: "Live Now", color: "text-emerald-400 bg-emerald-900/30 border-emerald-600/50 animate-pulse" };
    return { label: "Ended", color: "text-amber-400/80 bg-amber-950/30 border-amber-800/40" };
  };

  return (
    <div className="p-8 max-w-6xl mx-auto">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-8">
        <div>
          <h1 className="text-2xl font-bold text-slate-100">Exams</h1>
          <p className="text-slate-500 mt-1 text-sm">Create, manage, filter, and archive university examination papers</p>
        </div>
        <Link
          href="/admin/exams/new"
          className="flex items-center gap-2 bg-blue-600 hover:bg-blue-500 text-white text-sm font-medium px-4 py-2.5 rounded-xl transition-all shadow-lg shadow-blue-900/30 w-fit"
        >
          <Plus className="w-4 h-4" /> Create Exam
        </Link>
      </div>

      {/* Filters and Search Bar - Unified Single Row */}
      <div className="glass rounded-2xl p-2.5 mb-6 flex flex-wrap items-center justify-between gap-3">
        {/* Left: Search input */}
        <div className="relative flex-1 min-w-[200px] max-w-xs">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search exams by title..."
            className="w-full pl-9 pr-3 py-1.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-blue-500/50"
          />
        </div>

        {/* Middle: Status Filter Pills */}
        <div className="flex items-center gap-1 bg-[#0c1322]/90 border border-[#1e2d47] p-1 rounded-xl overflow-x-auto">
          <Filter className="w-3.5 h-3.5 text-slate-500 ml-1 mr-0.5 shrink-0 hidden sm:block" />
          {(["all", "live", "upcoming", "ended", "draft", "archived"] as const).map((key) => (
            <button
              key={key}
              onClick={() => setFilter(key)}
              className={`px-2.5 py-1 rounded-lg text-xs font-medium capitalize transition-all shrink-0 cursor-pointer ${
                filter === key
                  ? key === "archived"
                    ? "bg-purple-600 text-white shadow-sm shadow-purple-900/40"
                    : "bg-blue-600 text-white shadow-sm shadow-blue-900/40"
                  : "text-slate-400 hover:text-slate-200 hover:bg-[#1e2d47]/50"
              }`}
            >
              {key === "all" ? "All" : key === "archived" ? "Archived" : key}
            </button>
          ))}
        </div>

        {/* Right: Date Filter & Reset Controls */}
        <div className="flex items-center gap-2 shrink-0">
          <div className="flex items-center gap-1.5 bg-[#0c1322]/90 border border-[#1e2d47] px-2.5 py-1 rounded-xl text-xs">
            <CalendarDays className="w-3.5 h-3.5 text-slate-400 shrink-0" />
            <select
              value={datePreset}
              onChange={(e) => setDatePreset(e.target.value as any)}
              className="bg-transparent text-xs text-slate-200 focus:outline-none cursor-pointer pr-1"
            >
              <option value="all" className="bg-[#0c1322]">All Dates</option>
              <option value="today" className="bg-[#0c1322]">Today</option>
              <option value="tomorrow" className="bg-[#0c1322]">Tomorrow</option>
              <option value="this_week" className="bg-[#0c1322]">This Week</option>
              <option value="this_month" className="bg-[#0c1322]">This Month</option>
              <option value="custom" className="bg-[#0c1322]">Custom Date</option>
              <option value="range" className="bg-[#0c1322]">Custom Date Range</option>
            </select>
          </div>

          {/* Single custom date input */}
          {datePreset === "custom" && (
            <input
              type="date"
              value={customDate}
              onChange={(e) => setCustomDate(e.target.value)}
              className="bg-[#0c1322] border border-[#1e2d47] rounded-xl px-2.5 py-1 text-xs text-slate-200 focus:outline-none focus:border-blue-500/50"
            />
          )}

          {/* Date range inputs */}
          {datePreset === "range" && (
            <div className="flex items-center gap-1.5 text-xs text-slate-400">
              <input
                type="date"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
                className="bg-[#0c1322] border border-[#1e2d47] rounded-xl px-2 py-1 text-xs text-slate-200 focus:outline-none focus:border-blue-500/50"
              />
              <span>to</span>
              <input
                type="date"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
                className="bg-[#0c1322] border border-[#1e2d47] rounded-xl px-2 py-1 text-xs text-slate-200 focus:outline-none focus:border-blue-500/50"
              />
            </div>
          )}

          {(datePreset !== "all" || search || filter !== "all") && (
            <button
              onClick={() => {
                setSearch("");
                setFilter("all");
                setDatePreset("all");
                setCustomDate("");
                setDateFrom("");
                setDateTo("");
              }}
              className="flex items-center gap-1 px-2.5 py-1 rounded-xl text-xs text-slate-400 hover:text-slate-200 hover:bg-[#1e2d47]/60 transition-colors cursor-pointer shrink-0"
              title="Reset all filters"
            >
              <RotateCcw className="w-3 h-3" />
              <span>Reset</span>
            </button>
          )}
        </div>
      </div>

      {/* Exams Grid */}
      {loading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {[...Array(4)].map((_, i) => (
            <div key={i} className="h-44 rounded-2xl skeleton" />
          ))}
        </div>
      ) : exams.length === 0 ? (
        <div className="glass rounded-2xl p-12 text-center">
          <BookOpen className="w-12 h-12 text-slate-700 mx-auto mb-3" />
          <h3 className="text-base font-medium text-slate-300">No exams found</h3>
          <p className="text-slate-500 text-sm mt-1">
            {search || filter !== "all" || datePreset !== "all"
              ? "Try adjusting your search, status, or date filters"
              : "Get started by creating your first exam paper"}
          </p>
          <Link
            href="/admin/exams/new"
            className="inline-flex items-center gap-2 mt-4 px-4 py-2 rounded-xl text-xs font-medium bg-blue-600/20 text-blue-400 border border-blue-500/30 hover:bg-blue-600/30 transition-all"
          >
            <Plus className="w-3.5 h-3.5" /> Create Exam
          </Link>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {exams.map((exam) => {
            const status = getStatus(exam);
            const start = new Date(exam.scheduled_start);
            const end = new Date(exam.scheduled_end);
            const durationMin = Math.round(exam.duration_seconds / 60);
            const isEnded = status.label === "Ended";

            return (
              <div
                key={exam.id}
                className={`glass rounded-2xl p-5 border transition-all flex flex-col justify-between ${
                  exam.is_archived
                    ? "border-purple-500/20 bg-[#0d0d1b]/40 hover:border-purple-500/40"
                    : "border-[#1e2d47] hover:border-blue-500/30"
                }`}
              >
                <div>
                  <div className="flex items-start justify-between gap-3 mb-2">
                    <Link
                      href={`/admin/exams/${exam.id}`}
                      className="text-base font-semibold text-slate-100 hover:text-blue-400 transition-colors line-clamp-1"
                    >
                      {exam.title}
                    </Link>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <span
                        className={`text-xs px-2.5 py-0.5 rounded-full border ${status.color}`}
                      >
                        {status.label}
                      </span>
                      {exam.is_archived && (
                        <span className="text-xs px-2.5 py-0.5 rounded-full border bg-purple-500/15 text-purple-300 border-purple-500/30 font-semibold flex items-center gap-1">
                          <Archive className="w-3 h-3" /> Archived
                        </span>
                      )}
                    </div>
                  </div>

                  <p className="text-xs text-slate-400 line-clamp-2 mb-4">
                    {exam.description || "No description provided."}
                  </p>

                  {/* Metadata Chips */}
                  <div className="space-y-1.5 text-xs text-slate-400 mb-4 bg-[#0a0f1d]/60 p-3 rounded-xl border border-[#19243a]">
                    <div className="flex items-center gap-2">
                      <Calendar className="w-3.5 h-3.5 text-slate-500" />
                      <span>
                        {start.toLocaleDateString([], { month: "short", day: "numeric" })}{" "}
                        {start.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })} —{" "}
                        {end.toLocaleDateString([], { month: "short", day: "numeric" })}{" "}
                        {end.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                      </span>
                    </div>
                    <div className="flex items-center gap-4">
                      <div className="flex items-center gap-1.5">
                        <Clock className="w-3.5 h-3.5 text-slate-500" />
                        <span>{durationMin} mins</span>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <BookOpen className="w-3.5 h-3.5 text-slate-500" />
                        <span>{exam.questions?.length ?? 0} Questions</span>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <Users className="w-3.5 h-3.5 text-slate-500" />
                        <span>{exam.enrollment_count ?? 0} Enrolled</span>
                      </div>
                    </div>
                  </div>

                  {/* Allowed Languages */}
                  {exam.allowed_languages && exam.allowed_languages.length > 0 && (
                    <div className="flex flex-wrap gap-1 mb-4">
                      {exam.allowed_languages.map((lang) => (
                        <span
                          key={lang}
                          className="text-[10px] uppercase font-mono px-2 py-0.5 rounded bg-blue-950/40 text-blue-300/80 border border-blue-800/30"
                        >
                          {lang}
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                {/* Card Footer Actions */}
                <div className="flex items-center justify-between pt-3 border-t border-[#1e2d47]">
                  <div className="flex items-center gap-2">
                    {/* Archive / Restore Button */}
                    {exam.is_archived ? (
                      <button
                        onClick={() => handleRestore(exam)}
                        disabled={actionLoadingId === exam.id}
                        className="text-xs px-2.5 py-1 rounded-lg border font-semibold bg-purple-500/15 text-purple-300 border-purple-500/30 hover:bg-purple-500/25 transition-colors cursor-pointer flex items-center gap-1"
                        title="Restore exam to active list"
                      >
                        <RotateCcw className="w-3 h-3" /> Restore
                      </button>
                    ) : (isEnded || !exam.is_published) ? (
                      <button
                        onClick={() => handleArchive(exam)}
                        disabled={actionLoadingId === exam.id}
                        className="text-xs px-2.5 py-1 rounded-lg border font-medium bg-slate-800/80 text-slate-300 border-slate-700 hover:bg-slate-700 transition-colors cursor-pointer flex items-center gap-1"
                        title="Archive historical exam"
                      >
                        <Archive className="w-3 h-3" /> Archive
                      </button>
                    ) : null}

                    {/* Publish/Unpublish (for active non-archived exams) */}
                    {!exam.is_archived && (
                      <button
                        onClick={() => handleTogglePublish(exam)}
                        title={
                          !exam.is_published && (!exam.questions || exam.questions.length === 0)
                            ? "Add at least one question before publishing"
                            : exam.is_published
                            ? "Click to unpublish"
                            : "Click to publish"
                        }
                        className={`text-xs px-2.5 py-1 rounded-lg border font-medium transition-colors ${
                          exam.is_published
                            ? "bg-slate-800/80 text-slate-300 border-slate-700 hover:bg-slate-700 cursor-pointer"
                            : (!exam.questions || exam.questions.length === 0)
                            ? "bg-slate-800/40 text-slate-500 border-slate-800 cursor-not-allowed"
                            : "bg-emerald-600/20 text-emerald-400 border-emerald-500/30 hover:bg-emerald-600/30 cursor-pointer"
                        }`}
                      >
                        {exam.is_published ? "Unpublish" : "Publish"}
                      </button>
                    )}

                    {/* Delete option only for unpublished drafts */}
                    {!exam.is_archived && !exam.is_published && (
                      <button
                        onClick={() => handleDelete(exam)}
                        disabled={deletingId === exam.id}
                        className="p-1.5 rounded-lg text-slate-500 hover:text-red-400 hover:bg-red-500/10 cursor-pointer transition-colors"
                        title="Delete Draft Exam"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    )}
                  </div>

                  <Link
                    href={`/admin/exams/${exam.id}`}
                    className="flex items-center gap-1 text-xs font-medium text-blue-400 hover:text-blue-300 transition-colors"
                  >
                    View Exam <ChevronRight className="w-3.5 h-3.5" />
                  </Link>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Confirmation Dialog */}
      <ConfirmModal state={confirmModal} onClose={() => setConfirmModal(null)} />
    </div>
  );
}
