"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { papersApi } from "@/lib/api";
import { useAuthStore } from "@/lib/store";
import toast from "react-hot-toast";
import {
  FileSearch, Search, CheckCircle2, Clock,
  ArrowRight, BookOpen, GraduationCap, AlertCircle, RefreshCw, UserCheck
} from "lucide-react";

interface ReviewQueueItem {
  id: number;
  title: string;
  subject: number;
  subject_code?: string;
  subject_name?: string;
  department_name?: string;
  program_name?: string;
  semester?: number;
  version: number;
  status: string;
  author_name?: string;
  author_email?: string;
  total_marks: number;
  question_count: number;
  my_review_status: "pending" | "in_progress" | "submitted";
  created_at: string;
  updated_at: string;
}

export default function ReviewQueuePage() {
  const router = useRouter();
  const { user, hasHydrated } = useAuthStore();
  const isFaculty = user?.role === "faculty";
  const isAdmin = user?.role === "admin";

  const [papers, setPapers] = useState<ReviewQueueItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("all");

  const loadQueue = async () => {
    setLoading(true);
    try {
      const res = await papersApi.reviewQueue();
      if (res.data?.success && Array.isArray(res.data.data)) {
        setPapers(res.data.data);
      } else {
        setPapers([]);
      }
    } catch (err: any) {
      toast.error(err?.response?.data?.errors?.detail || "Failed to load review queue.");
      setPapers([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!hasHydrated) return;
    loadQueue();
  }, [hasHydrated]);

  const filteredPapers = papers.filter((p) => {
    const matchesSearch =
      (p.title || "").toLowerCase().includes(search.toLowerCase()) ||
      (p.subject_name || "").toLowerCase().includes(search.toLowerCase()) ||
      (p.subject_code || "").toLowerCase().includes(search.toLowerCase()) ||
      (p.author_name || "").toLowerCase().includes(search.toLowerCase());

    const matchesStatus =
      statusFilter === "all" || p.my_review_status === statusFilter;

    return matchesSearch && matchesStatus;
  });

  const getStatusBadge = (reviewStatus: string) => {
    switch (reviewStatus) {
      case "submitted":
        return (
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-emerald-500/10 text-emerald-600 border border-emerald-500/20">
            <CheckCircle2 className="w-3.5 h-3.5" />
            Submitted
          </span>
        );
      case "in_progress":
        return (
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-blue-500/10 text-blue-600 border border-blue-500/20">
            <Clock className="w-3.5 h-3.5" />
            In Progress
          </span>
        );
      case "pending":
      default:
        return (
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-500/10 text-amber-600 border border-amber-500/20">
            <AlertCircle className="w-3.5 h-3.5" />
            Pending Review
          </span>
        );
    }
  };

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-border/60 pb-5">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold text-primary uppercase tracking-wider mb-1">
            <FileSearch className="w-4 h-4" />
            Question Paper Review Workflow
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">
            Review Queue
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            Approved common question papers in your assigned subjects available for peer review and feedback.
          </p>
        </div>

        <button
          onClick={loadQueue}
          disabled={loading}
          className="inline-flex items-center gap-2 px-3 py-2 text-xs font-medium rounded-lg border border-border bg-card hover:bg-muted text-foreground transition-colors self-start md:self-auto cursor-pointer"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {/* Filters */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
        <div className="relative flex-1 max-w-md">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
          <input
            type="text"
            placeholder="Search by title, subject, code, or author..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-9 pr-4 py-2 text-xs rounded-lg border border-border bg-background text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary"
          />
        </div>

        <div className="flex items-center gap-2 overflow-x-auto pb-1 sm:pb-0">
          {[
            { id: "all", label: "All Papers" },
            { id: "pending", label: "Pending" },
            { id: "in_progress", label: "In Progress" },
            { id: "submitted", label: "Submitted" },
          ].map((tab) => (
            <button
              key={tab.id}
              onClick={() => setStatusFilter(tab.id)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors whitespace-nowrap cursor-pointer ${
                statusFilter === tab.id
                  ? "bg-primary text-primary-foreground font-semibold shadow-xs"
                  : "bg-card border border-border text-muted-foreground hover:text-foreground hover:bg-muted"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Papers Grid */}
      {loading ? (
        <div className="flex flex-col items-center justify-center p-16 bg-card/40 rounded-xl border border-border/60">
          <RefreshCw className="w-8 h-8 text-primary animate-spin mb-3" />
          <p className="text-xs text-muted-foreground">Loading approved papers for review...</p>
        </div>
      ) : filteredPapers.length === 0 ? (
        <div className="flex flex-col items-center justify-center p-16 bg-card/40 rounded-xl border border-dashed border-border/80 text-center">
          <div className="p-3 bg-muted/60 rounded-full mb-3 text-muted-foreground">
            <BookOpen className="w-6 h-6" />
          </div>
          <h3 className="text-sm font-semibold text-foreground">No papers in your review queue</h3>
          <p className="text-xs text-muted-foreground mt-1 max-w-sm">
            {search || statusFilter !== "all"
              ? "No papers match your search and filter criteria."
              : "When peer faculty papers in your subjects are approved by the Admin, they will appear here for your review and feedback."}
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {filteredPapers.map((paper) => (
            <div
              key={paper.id}
              className="group relative flex flex-col justify-between bg-card rounded-xl border border-border/70 hover:border-primary/50 shadow-xs hover:shadow-md transition-all p-5"
            >
              <div>
                {/* Subject & Status */}
                <div className="flex items-center justify-between gap-2 mb-3">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-primary truncate">
                    <GraduationCap className="w-3.5 h-3.5 shrink-0" />
                    <span className="truncate">
                      {paper.subject_code ? `${paper.subject_code} — ` : ""}
                      {paper.subject_name || `Subject #${paper.subject}`}
                    </span>
                  </div>
                  <div>{getStatusBadge(paper.my_review_status)}</div>
                </div>

                {/* Title */}
                <h3 className="text-base font-bold text-foreground group-hover:text-primary transition-colors line-clamp-2 mb-2">
                  {paper.title}
                </h3>

                {/* Metadata Pills */}
                <div className="flex flex-wrap items-center gap-1.5 mb-4 text-[11px] text-muted-foreground">
                  <span className="px-2 py-0.5 rounded bg-muted font-medium text-foreground">
                    Version v{paper.version}
                  </span>
                  <span className="px-2 py-0.5 rounded bg-emerald-500/10 text-emerald-600 font-medium border border-emerald-500/20">
                    Approved
                  </span>
                  {paper.semester && (
                    <span className="px-2 py-0.5 rounded bg-muted">
                      Semester {paper.semester}
                    </span>
                  )}
                  <span className="px-2 py-0.5 rounded bg-muted">
                    {paper.question_count} Questions
                  </span>
                  <span className="px-2 py-0.5 rounded bg-muted">
                    {paper.total_marks} Marks
                  </span>
                </div>

                {/* Author Info */}
                <div className="pt-3 border-t border-border/50 flex items-center gap-2 text-xs text-muted-foreground">
                  <UserCheck className="w-3.5 h-3.5 shrink-0 text-muted-foreground/70" />
                  <span className="truncate">
                    Author: <strong className="text-foreground font-medium">{paper.author_name || paper.author_email || "Peer Faculty"}</strong>
                  </span>
                </div>
              </div>

              {/* Action Button */}
              <div className="mt-5 pt-3 border-t border-border/50 flex items-center justify-between">
                <span className="text-[11px] text-muted-foreground">
                  {paper.my_review_status === "submitted"
                    ? "Feedback submitted"
                    : paper.my_review_status === "in_progress"
                    ? "Draft in progress"
                    : "Awaiting your review"}
                </span>

                <Link
                  href={`/admin/papers/review/${paper.id}`}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-primary text-primary-foreground hover:bg-primary/90 transition-all shadow-xs cursor-pointer"
                >
                  {paper.my_review_status === "submitted" ? "View / Edit Review" : "Review Paper"}
                  <ArrowRight className="w-3.5 h-3.5" />
                </Link>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
