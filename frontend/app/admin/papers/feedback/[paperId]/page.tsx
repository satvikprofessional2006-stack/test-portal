"use client";

import { useEffect, useState, use } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { papersApi } from "@/lib/api";
import { useAuthStore } from "@/lib/store";
import toast from "react-hot-toast";
import {
  ArrowLeft, MessageSquare, Copy, Sparkles,
  BookOpen, GraduationCap, Users, CheckCircle2, Shield,
  FileCheck, Clock, UserCheck, HelpCircle, ListCheck, AlertCircle
} from "lucide-react";

interface CommentItem {
  id?: number;
  reviewer_name?: string;
  reviewer_email?: string;
  comment?: string;
  overall_feedback?: string;
  created_at?: string;
  submitted_at?: string;
}

interface QuestionFeedbackGroup {
  id: number;
  order: number;
  question_type: string;
  title: string;
  content: string;
  marks: number;
  difficulty?: string;
  feedbacks: CommentItem[];
}

interface FeedbackDetailResponse {
  paper: {
    id: number;
    title: string;
    code: string;
    version: number;
    status: string;
    subject: number;
    subject_code?: string;
    subject_name?: string;
    department_name?: string;
    program_name?: string;
    semester?: number;
    total_marks: number;
    time_limit_minutes?: number;
    author_name?: string;
    author_email?: string;
  };
  question_feedbacks: QuestionFeedbackGroup[];
  overall_feedbacks: CommentItem[];
  stats: {
    total_feedbacks: number;
    questions_commented: number;
    reviewer_count: number;
  };
}

export default function PaperFeedbackDetailPage({ params }: { params: Promise<{ paperId: string }> }) {
  const resolvedParams = use(params);
  const paperId = parseInt(resolvedParams.paperId, 10);
  const router = useRouter();
  const { user, hasHydrated } = useAuthStore();

  const [loading, setLoading] = useState(true);
  const [creatingVersion, setCreatingVersion] = useState(false);
  const [data, setData] = useState<FeedbackDetailResponse | null>(null);

  const loadFeedback = async () => {
    setLoading(true);
    try {
      const res = await papersApi.feedbackDetail(paperId);
      if (res.data?.success && res.data.data) {
        setData(res.data.data);
      }
    } catch (err: any) {
      toast.error(err?.response?.data?.errors?.detail || "Failed to load paper feedback.");
      router.push("/admin/papers/feedback-received");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!hasHydrated) return;
    loadFeedback();
  }, [hasHydrated, paperId]);

  const handleCreateNewVersion = async () => {
    if (!data?.paper) return;
    const confirmed = window.confirm(
      `Create a new version (v${data.paper.version + 1}) based on this paper? You will be able to edit questions based on reviewer feedback.`
    );
    if (!confirmed) return;

    setCreatingVersion(true);
    try {
      const res = await papersApi.newVersion(paperId);
      if (res.data?.success && res.data.data?.id) {
        toast.success(`Created version v${res.data.data.version || data.paper.version + 1}! Redirecting to editor...`);
        router.push(`/admin/papers/${res.data.data.id}`);
      } else {
        toast.error("Failed to create new version.");
      }
    } catch (err: any) {
      toast.error(err?.response?.data?.errors?.detail || "Error creating new version.");
    } finally {
      setCreatingVersion(false);
    }
  };

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center p-20 min-h-[50vh]">
        <div className="w-8 h-8 rounded-full border-2 border-primary border-t-transparent animate-spin mb-3" />
        <p className="text-xs text-muted-foreground">Loading peer review feedback...</p>
      </div>
    );
  }

  if (!data) return null;

  const { paper, question_feedbacks, overall_feedbacks, stats } = data;

  return (
    <div className="space-y-6 max-w-6xl mx-auto pb-16">
      {/* Top Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border/60 pb-4">
        <div className="flex items-center gap-3">
          <Link
            href="/admin/papers/feedback-received"
            className="p-2 rounded-lg border border-border bg-card hover:bg-muted text-muted-foreground hover:text-foreground transition-colors"
          >
            <ArrowLeft className="w-4 h-4" />
          </Link>
          <div>
            <div className="flex items-center gap-2 text-xs font-semibold text-primary uppercase tracking-wider">
              <GraduationCap className="w-3.5 h-3.5" />
              {paper.subject_code ? `${paper.subject_code} — ` : ""}
              {paper.subject_name || `Subject #${paper.subject}`}
            </div>
            <h1 className="text-xl font-bold tracking-tight text-foreground flex items-center gap-2">
              {paper.title}
              <span className="px-2 py-0.5 rounded text-xs font-semibold bg-muted text-muted-foreground">
                v{paper.version}
              </span>
            </h1>
          </div>
        </div>

        {/* Action: Create New Version */}
        <div className="flex items-center gap-2.5">
          <button
            onClick={handleCreateNewVersion}
            disabled={creatingVersion}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold bg-primary text-primary-foreground hover:bg-primary/90 transition-all shadow-xs cursor-pointer"
          >
            <Copy className={`w-3.5 h-3.5 ${creatingVersion ? "animate-spin" : ""}`} />
            Create New Version (v{paper.version + 1})
          </button>
        </div>
      </div>

      {/* Summary Banner */}
      <div className="bg-card rounded-xl border border-border/70 p-5 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-6 text-xs">
            <div>
              <span className="text-muted-foreground block text-[11px]">Paper Status</span>
              <span className="px-2.5 py-0.5 rounded-full bg-emerald-500/10 text-emerald-600 font-semibold border border-emerald-500/20 capitalize inline-block mt-0.5">
                {paper.status}
              </span>
            </div>
            <div>
              <span className="text-muted-foreground block text-[11px]">Peer Reviewers</span>
              <strong className="text-foreground text-sm font-bold block mt-0.5">
                {stats.reviewer_count} Faculty
              </strong>
            </div>
            <div>
              <span className="text-muted-foreground block text-[11px]">Total Comments</span>
              <strong className="text-foreground text-sm font-bold block mt-0.5">
                {stats.total_feedbacks}
              </strong>
            </div>
            <div>
              <span className="text-muted-foreground block text-[11px]">Questions Commented</span>
              <strong className="text-foreground text-sm font-bold block mt-0.5">
                {stats.questions_commented} of {question_feedbacks.length}
              </strong>
            </div>
          </div>

          <div className="text-[11px] text-muted-foreground flex items-center gap-1.5 bg-muted/60 px-3 py-1.5 rounded-lg">
            <Shield className="w-3.5 h-3.5 text-primary" />
            <span>
              v{paper.version} is approved and immutable. Incorporate peer feedback by clicking <strong>Create New Version</strong>.
            </span>
          </div>
        </div>
      </div>

      {/* ─── Question-Grouped Feedback ─── */}
      <div className="space-y-5">
        <div className="flex items-center justify-between border-b border-border/60 pb-2">
          <h2 className="text-base font-bold text-foreground flex items-center gap-2">
            <ListCheck className="w-4 h-4 text-primary" />
            Question-by-Question Review Feedback
          </h2>
          <span className="text-xs text-muted-foreground">
            {question_feedbacks.length} Questions
          </span>
        </div>

        {question_feedbacks.length === 0 ? (
          <div className="p-8 text-center bg-card rounded-xl border border-dashed border-border text-xs text-muted-foreground">
            No questions found on this paper.
          </div>
        ) : (
          question_feedbacks.map((q, idx) => (
            <div
              key={q.id}
              className="bg-card rounded-xl border border-border/70 shadow-xs overflow-hidden"
            >
              {/* Question Header */}
              <div className="px-5 py-3 bg-muted/30 border-b border-border/60 flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                  <span className="flex items-center justify-center w-6 h-6 rounded-md bg-primary/10 text-primary font-bold text-xs">
                    Q{idx + 1}
                  </span>
                  <span className="text-xs font-semibold uppercase tracking-wider px-2 py-0.5 rounded bg-muted text-foreground">
                    {q.question_type.replace(/_/g, " ")}
                  </span>
                  {q.difficulty && (
                    <span className="text-[11px] px-2 py-0.5 rounded bg-muted/80 text-muted-foreground capitalize">
                      {q.difficulty}
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-3">
                  <span className="text-xs font-semibold text-foreground">
                    {q.marks} {q.marks === 1 ? "Mark" : "Marks"}
                  </span>
                  <span
                    className={`text-[11px] font-medium px-2 py-0.5 rounded-full border ${
                      q.feedbacks.length > 0
                        ? "text-emerald-600 bg-emerald-500/10 border-emerald-500/20"
                        : "text-muted-foreground bg-muted/60 border-border"
                    }`}
                  >
                    {q.feedbacks.length} {q.feedbacks.length === 1 ? "comment" : "comments"}
                  </span>
                </div>
              </div>

              {/* Question Content */}
              <div className="p-5 space-y-4">
                {q.title && (
                  <h3 className="text-sm font-semibold text-foreground">
                    {q.title}
                  </h3>
                )}

                <div className="text-xs text-foreground/90 whitespace-pre-wrap leading-relaxed bg-background/50 p-3.5 rounded-lg border border-border/50">
                  {q.content}
                </div>

                {/* Reviewer Comments for Q */}
                <div className="pt-2">
                  <h4 className="text-xs font-bold text-foreground uppercase tracking-wider mb-2 flex items-center gap-1.5">
                    <MessageSquare className="w-3.5 h-3.5 text-primary" />
                    Feedback for Q{idx + 1}:
                  </h4>

                  {q.feedbacks.length === 0 ? (
                    <div className="p-3 bg-muted/20 rounded-lg border border-border/40 text-xs text-muted-foreground italic">
                      No feedback submitted for this question yet.
                    </div>
                  ) : (
                    <div className="space-y-2">
                      {q.feedbacks.map((fb, fbIdx) => (
                        <div
                          key={fbIdx}
                          className="p-3 rounded-lg border border-border/60 bg-muted/15 flex flex-col gap-1"
                        >
                          <div className="flex items-center justify-between text-[11px]">
                            <span className="font-semibold text-foreground flex items-center gap-1.5">
                              <UserCheck className="w-3.5 h-3.5 text-primary" />
                              {fb.reviewer_name || fb.reviewer_email || `Reviewer ${fbIdx + 1}`}
                            </span>
                            {fb.created_at && (
                              <span className="text-muted-foreground">
                                {new Date(fb.created_at).toLocaleDateString()}
                              </span>
                            )}
                          </div>
                          <p className="text-xs text-foreground/90 leading-relaxed whitespace-pre-wrap mt-0.5">
                            "{fb.comment}"
                          </p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          ))
        )}
      </div>

      {/* ─── Overall Paper Feedback ─── */}
      <div className="space-y-4 pt-4">
        <div className="flex items-center justify-between border-b border-border/60 pb-2">
          <h2 className="text-base font-bold text-foreground flex items-center gap-2">
            <MessageSquare className="w-4 h-4 text-primary" />
            Overall Paper Feedback
          </h2>
          <span className="text-xs text-muted-foreground">
            {overall_feedbacks.length} Reviews with Overall Comments
          </span>
        </div>

        {overall_feedbacks.length === 0 ? (
          <div className="p-8 text-center bg-card rounded-xl border border-dashed border-border text-xs text-muted-foreground">
            No overall paper feedback has been submitted yet.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {overall_feedbacks.map((ofb, ofbIdx) => (
              <div
                key={ofbIdx}
                className="bg-card rounded-xl border border-border/70 p-4 shadow-xs flex flex-col justify-between"
              >
                <div>
                  <div className="flex items-center justify-between text-xs pb-2 border-b border-border/40 mb-2.5">
                    <span className="font-semibold text-foreground flex items-center gap-1.5">
                      <UserCheck className="w-3.5 h-3.5 text-primary" />
                      {ofb.reviewer_name || ofb.reviewer_email || `Faculty Reviewer ${ofbIdx + 1}`}
                    </span>
                    {ofb.submitted_at && (
                      <span className="text-[11px] text-muted-foreground">
                        {new Date(ofb.submitted_at).toLocaleDateString()}
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-foreground/90 leading-relaxed whitespace-pre-wrap">
                    "{ofb.overall_feedback}"
                  </p>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
