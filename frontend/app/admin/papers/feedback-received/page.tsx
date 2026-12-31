"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { papersApi } from "@/lib/api";
import { useAuthStore } from "@/lib/store";
import toast from "react-hot-toast";
import {
  MessageSquare, Search, ArrowRight, BookOpen,
  GraduationCap, RefreshCw, Users, MessageCircle, FileText
} from "lucide-react";

interface FeedbackReceivedItem {
  id: number;
  title: string;
  code: string;
  subject: number;
  subject_code?: string;
  subject_name?: string;
  department_name?: string;
  program_name?: string;
  semester?: number;
  version: number;
  status: string;
  total_marks: number;
  total_feedbacks: number;
  questions_commented: number;
  reviewer_count: number;
  created_at: string;
  updated_at: string;
}

export default function FeedbackReceivedPage() {
  const router = useRouter();
  const { user, hasHydrated } = useAuthStore();

  const [papers, setPapers] = useState<FeedbackReceivedItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");

  const loadFeedbackList = async () => {
    setLoading(true);
    try {
      const res = await papersApi.feedbackReceivedList();
      if (res.data?.success && Array.isArray(res.data.data)) {
        setPapers(res.data.data);
      } else {
        setPapers([]);
      }
    } catch (err: any) {
      toast.error(err?.response?.data?.errors?.detail || "Failed to load received feedback.");
      setPapers([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!hasHydrated) return;
    loadFeedbackList();
  }, [hasHydrated]);

  const filteredPapers = papers.filter((p) => {
    return (
      (p.title || "").toLowerCase().includes(search.toLowerCase()) ||
      (p.subject_name || "").toLowerCase().includes(search.toLowerCase()) ||
      (p.subject_code || "").toLowerCase().includes(search.toLowerCase())
    );
  });

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-border/60 pb-5">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold text-primary uppercase tracking-wider mb-1">
            <MessageSquare className="w-4 h-4" />
            Faculty Review Feedback
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">
            Feedback Received
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            Feedback provided by subject peer faculty on question papers authored by you.
          </p>
        </div>

        <button
          onClick={loadFeedbackList}
          disabled={loading}
          className="inline-flex items-center gap-2 px-3 py-2 text-xs font-medium rounded-lg border border-border bg-card hover:bg-muted text-foreground transition-colors self-start md:self-auto cursor-pointer"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {/* Search Bar */}
      <div className="flex items-center justify-between gap-3 max-w-md">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
          <input
            type="text"
            placeholder="Search authored papers..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-9 pr-4 py-2 text-xs rounded-lg border border-border bg-background text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary"
          />
        </div>
      </div>

      {/* Grid */}
      {loading ? (
        <div className="flex flex-col items-center justify-center p-16 bg-card/40 rounded-xl border border-border/60">
          <RefreshCw className="w-8 h-8 text-primary animate-spin mb-3" />
          <p className="text-xs text-muted-foreground">Loading received peer reviews...</p>
        </div>
      ) : filteredPapers.length === 0 ? (
        <div className="flex flex-col items-center justify-center p-16 bg-card/40 rounded-xl border border-dashed border-border/80 text-center">
          <div className="p-3 bg-muted/60 rounded-full mb-3 text-muted-foreground">
            <MessageCircle className="w-6 h-6" />
          </div>
          <h3 className="text-sm font-semibold text-foreground">No peer review feedback received yet</h3>
          <p className="text-xs text-muted-foreground mt-1 max-w-sm">
            {search
              ? "No papers match your search query."
              : "When peer faculty submit reviews on your approved question papers, the feedback will appear here."}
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
                {/* Subject & Version */}
                <div className="flex items-center justify-between gap-2 mb-3">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-primary truncate">
                    <GraduationCap className="w-3.5 h-3.5 shrink-0" />
                    <span className="truncate">
                      {paper.subject_code ? `${paper.subject_code} — ` : ""}
                      {paper.subject_name || `Subject #${paper.subject}`}
                    </span>
                  </div>
                  <span className="px-2 py-0.5 rounded-full text-xs font-semibold bg-emerald-500/10 text-emerald-600 border border-emerald-500/20 capitalize">
                    {paper.status}
                  </span>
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
                  {paper.semester && (
                    <span className="px-2 py-0.5 rounded bg-muted">
                      Semester {paper.semester}
                    </span>
                  )}
                  <span className="px-2 py-0.5 rounded bg-muted">
                    {paper.total_marks} Marks
                  </span>
                </div>

                {/* Feedback Metrics */}
                <div className="p-3 bg-muted/30 rounded-lg border border-border/50 space-y-1.5 text-xs">
                  <div className="flex items-center justify-between text-muted-foreground">
                    <span className="flex items-center gap-1.5">
                      <MessageSquare className="w-3.5 h-3.5 text-primary" />
                      Feedback Comments:
                    </span>
                    <strong className="text-foreground font-semibold">
                      {paper.total_feedbacks}
                    </strong>
                  </div>
                  <div className="flex items-center justify-between text-muted-foreground">
                    <span className="flex items-center gap-1.5">
                      <FileText className="w-3.5 h-3.5 text-primary" />
                      Questions Commented:
                    </span>
                    <strong className="text-foreground font-semibold">
                      {paper.questions_commented}
                    </strong>
                  </div>
                  <div className="flex items-center justify-between text-muted-foreground">
                    <span className="flex items-center gap-1.5">
                      <Users className="w-3.5 h-3.5 text-primary" />
                      Peer Reviewers:
                    </span>
                    <strong className="text-foreground font-semibold">
                      {paper.reviewer_count}
                    </strong>
                  </div>
                </div>
              </div>

              {/* Action Button */}
              <div className="mt-5 pt-3 border-t border-border/50 flex items-center justify-between">
                <span className="text-[11px] text-muted-foreground">
                  {paper.total_feedbacks > 0
                    ? `${paper.total_feedbacks} comments to review`
                    : "No comments yet"}
                </span>

                <Link
                  href={`/admin/papers/feedback/${paper.id}`}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-primary text-primary-foreground hover:bg-primary/90 transition-all shadow-xs cursor-pointer"
                >
                  Open Feedback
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
