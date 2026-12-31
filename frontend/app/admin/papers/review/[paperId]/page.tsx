"use client";

import { useEffect, useState, use } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { papersApi } from "@/lib/api";
import { useAuthStore } from "@/lib/store";
import toast from "react-hot-toast";
import {
  ArrowLeft, CheckCircle2, Clock, Save, Send,
  AlertCircle, BookOpen, GraduationCap, UserCheck, MessageSquare,
  FileCheck, Shield, HelpCircle, Code, ListCheck, Sparkles
} from "lucide-react";

interface QuestionFeedbackItem {
  question_id: number;
  comment: string;
}

interface QuestionData {
  id: number;
  question_type: string;
  title: string;
  content: string;
  order: number;
  marks: number;
  difficulty?: string;
  options?: any[];
  testcases?: any[];
  metadata?: any;
}

interface ReviewPaperData {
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
    approved_by_name?: string;
    approved_at?: string;
    questions?: QuestionData[];
  };
  review: {
    id?: number;
    review_status: "pending" | "in_progress" | "submitted";
    overall_feedback: string;
    question_feedbacks: QuestionFeedbackItem[];
    submitted_at?: string;
  };
}

export default function ReviewPaperPage({ params }: { params: Promise<{ paperId: string }> }) {
  const resolvedParams = use(params);
  const paperId = parseInt(resolvedParams.paperId, 10);
  const router = useRouter();
  const { user, hasHydrated } = useAuthStore();

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [data, setData] = useState<ReviewPaperData | null>(null);

  // Form states
  const [overallFeedback, setOverallFeedback] = useState("");
  const [questionFeedbacks, setQuestionFeedbacks] = useState<Record<number, string>>({});
  const [activeQuestionTab, setActiveQuestionTab] = useState<number | "all">("all");

  const loadData = async () => {
    setLoading(true);
    try {
      const res = await papersApi.reviewDetail(paperId);
      if (res.data?.success && res.data.data) {
        const payload: ReviewPaperData = res.data.data;
        setData(payload);
        setOverallFeedback(payload.review?.overall_feedback || "");

        const qfMap: Record<number, string> = {};
        (payload.review?.question_feedbacks || []).forEach((qf) => {
          qfMap[qf.question_id] = qf.comment || "";
        });
        setQuestionFeedbacks(qfMap);
      }
    } catch (err: any) {
      toast.error(err?.response?.data?.errors?.detail || "Failed to load paper for review.");
      router.push("/admin/papers/review-queue");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!hasHydrated) return;
    loadData();
  }, [hasHydrated, paperId]);

  const handleSaveReview = async (submit: boolean = false) => {
    setSaving(true);
    try {
      const qfList: QuestionFeedbackItem[] = Object.entries(questionFeedbacks)
        .map(([qIdStr, comment]) => ({
          question_id: parseInt(qIdStr, 10),
          comment: comment.trim(),
        }))
        .filter((item) => item.comment.length > 0);

      const res = await papersApi.submitReview(paperId, {
        overall_feedback: overallFeedback.trim(),
        question_feedbacks: qfList,
        submit,
      });

      if (res.data?.success) {
        toast.success(submit ? "Review submitted successfully!" : "Review saved as draft.");
        // Refresh local review state
        setData((prev) => {
          if (!prev) return prev;
          return {
            ...prev,
            review: {
              ...prev.review,
              review_status: submit ? "submitted" : "in_progress",
              overall_feedback: overallFeedback.trim(),
              question_feedbacks: qfList,
            },
          };
        });
      }
    } catch (err: any) {
      toast.error(err?.response?.data?.errors?.detail || "Failed to save review.");
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center p-20 min-h-[50vh]">
        <div className="w-8 h-8 rounded-full border-2 border-primary border-t-transparent animate-spin mb-3" />
        <p className="text-xs text-muted-foreground">Loading approved question paper...</p>
      </div>
    );
  }

  if (!data) return null;

  const { paper, review } = data;
  const questions = paper.questions || [];

  return (
    <div className="space-y-6 max-w-6xl mx-auto pb-16">
      {/* Top Breadcrumb & Status */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border/60 pb-4">
        <div className="flex items-center gap-3">
          <Link
            href="/admin/papers/review-queue"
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

        <div className="flex items-center gap-2.5">
          <div className="flex items-center gap-2">
            <span className="text-xs text-muted-foreground">Your Review Status:</span>
            {review.review_status === "submitted" ? (
              <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold bg-emerald-500/10 text-emerald-600 border border-emerald-500/20">
                <CheckCircle2 className="w-3.5 h-3.5" /> Submitted
              </span>
            ) : review.review_status === "in_progress" ? (
              <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold bg-blue-500/10 text-blue-600 border border-blue-500/20">
                <Clock className="w-3.5 h-3.5" /> In Progress
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-500/10 text-amber-600 border border-amber-500/20">
                <AlertCircle className="w-3.5 h-3.5" /> Pending
              </span>
            )}
          </div>

          <button
            onClick={() => handleSaveReview(false)}
            disabled={saving}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border border-border bg-card hover:bg-muted text-foreground transition-colors cursor-pointer"
          >
            <Save className="w-3.5 h-3.5" />
            Save Draft
          </button>

          <button
            onClick={() => handleSaveReview(true)}
            disabled={saving}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-primary text-primary-foreground hover:bg-primary/90 transition-all shadow-xs cursor-pointer"
          >
            <Send className="w-3.5 h-3.5" />
            Submit Review
          </button>
        </div>
      </div>

      {/* Paper Metadata Banner (Read-only notice) */}
      <div className="bg-card rounded-xl border border-border/70 p-4 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-4 text-xs">
          <div className="flex flex-wrap items-center gap-4">
            <div>
              <span className="text-muted-foreground">Author:</span>{" "}
              <strong className="text-foreground font-medium">
                {paper.author_name || paper.author_email || "Peer Faculty"}
              </strong>
            </div>
            <div>
              <span className="text-muted-foreground">Status:</span>{" "}
              <span className="px-2 py-0.5 rounded bg-emerald-500/10 text-emerald-600 font-semibold border border-emerald-500/20">
                Approved (Read-Only)
              </span>
            </div>
            <div>
              <span className="text-muted-foreground">Total Marks:</span>{" "}
              <strong className="text-foreground font-medium">{paper.total_marks}</strong>
            </div>
            {paper.time_limit_minutes && (
              <div>
                <span className="text-muted-foreground">Duration:</span>{" "}
                <strong className="text-foreground font-medium">{paper.time_limit_minutes} mins</strong>
              </div>
            )}
            <div>
              <span className="text-muted-foreground">Questions:</span>{" "}
              <strong className="text-foreground font-medium">{questions.length}</strong>
            </div>
          </div>

          <div className="text-[11px] text-muted-foreground flex items-center gap-1 bg-muted/60 px-2.5 py-1 rounded-md">
            <Shield className="w-3.5 h-3.5 text-primary" />
            Approved paper is immutable. You can submit review feedback below.
          </div>
        </div>
      </div>

      {/* Overall Paper Feedback Box */}
      <div className="bg-card rounded-xl border border-border/70 p-5 shadow-xs">
        <div className="flex items-center gap-2 mb-2">
          <MessageSquare className="w-4 h-4 text-primary" />
          <h2 className="text-sm font-bold text-foreground">Overall Paper Feedback</h2>
        </div>
        <p className="text-xs text-muted-foreground mb-3">
          Provide comprehensive feedback regarding syllabus coverage, balance, difficulty level, and overall quality of this paper version.
        </p>
        <textarea
          rows={4}
          value={overallFeedback}
          onChange={(e) => setOverallFeedback(e.target.value)}
          placeholder="Write overall feedback for the author... (e.g., Overall paper is well balanced across units. Consider adding more practical problem-solving questions.)"
          className="w-full p-3 text-xs rounded-lg border border-border bg-background text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary leading-relaxed"
        />
      </div>

      {/* Questions Review Section */}
      <div className="space-y-4">
        <div className="flex items-center justify-between border-b border-border/60 pb-2">
          <h2 className="text-base font-bold text-foreground flex items-center gap-2">
            <ListCheck className="w-4 h-4 text-primary" />
            Question-Specific Review & Feedback
          </h2>
          <span className="text-xs text-muted-foreground">
            {questions.length} Questions in this Paper
          </span>
        </div>

        {questions.length === 0 ? (
          <div className="p-8 text-center bg-card rounded-xl border border-dashed border-border text-xs text-muted-foreground">
            This paper has no questions configured.
          </div>
        ) : (
          questions.map((q, idx) => {
            const hasComment = (questionFeedbacks[q.id] || "").trim().length > 0;
            return (
              <div
                key={q.id}
                className="bg-card rounded-xl border border-border/70 shadow-xs overflow-hidden transition-all"
              >
                {/* Question Header */}
                <div className="px-5 py-3.5 bg-muted/30 border-b border-border/60 flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5">
                    <span className="flex items-center justify-center w-6 h-6 rounded-md bg-primary/10 text-primary font-bold text-xs">
                      Q{idx + 1}
                    </span>
                    <span className="text-xs font-semibold uppercase tracking-wider px-2 py-0.5 rounded bg-muted text-foreground">
                      {q.question_type.replace(/_/g, " ")}
                    </span>
                    {q.difficulty && (
                      <span className="text-[11px] px-2 py-0.5 rounded bg-muted/80 text-muted-foreground font-medium capitalize">
                        {q.difficulty}
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-3">
                    <span className="text-xs font-semibold text-foreground">
                      {q.marks} {q.marks === 1 ? "Mark" : "Marks"}
                    </span>
                    {hasComment && (
                      <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-600 bg-emerald-500/10 px-2 py-0.5 rounded-full border border-emerald-500/20">
                        <CheckCircle2 className="w-3 h-3" />
                        Commented
                      </span>
                    )}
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

                  {/* MCQ Options Display */}
                  {q.options && Array.isArray(q.options) && q.options.length > 0 && (
                    <div className="space-y-1.5 pt-1">
                      <p className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">
                        Options:
                      </p>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        {q.options.map((opt: any, optIdx: number) => (
                          <div
                            key={optIdx}
                            className={`p-2.5 rounded-lg border text-xs flex items-center justify-between ${
                              opt.is_correct
                                ? "border-emerald-500/30 bg-emerald-500/5 text-emerald-800 dark:text-emerald-300"
                                : "border-border/60 bg-muted/20 text-foreground"
                            }`}
                          >
                            <span>{opt.text || opt.content || `Option ${optIdx + 1}`}</span>
                            {opt.is_correct && (
                              <span className="text-[10px] font-bold text-emerald-600 uppercase">Correct</span>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Feedback Area for this Question */}
                  <div className="pt-3 border-t border-border/50">
                    <label className="flex items-center gap-1.5 text-xs font-semibold text-foreground mb-1.5">
                      <MessageSquare className="w-3.5 h-3.5 text-primary" />
                      Reviewer Feedback for Q{idx + 1}:
                    </label>
                    <textarea
                      rows={2}
                      value={questionFeedbacks[q.id] || ""}
                      onChange={(e) =>
                        setQuestionFeedbacks((prev) => ({
                          ...prev,
                          [q.id]: e.target.value,
                        }))
                      }
                      placeholder={`Add question-specific feedback for Q${idx + 1}... (e.g. Option C could be worded more clearly; difficulty is high for 2 marks.)`}
                      className="w-full p-2.5 text-xs rounded-lg border border-border bg-background text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary leading-relaxed"
                    />
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Bottom Sticky Action Bar */}
      <div className="sticky bottom-4 z-20 bg-card/90 backdrop-blur-md rounded-xl border border-border/80 p-3.5 shadow-lg flex items-center justify-between">
        <div className="text-xs text-muted-foreground">
          {Object.values(questionFeedbacks).filter((c) => c.trim().length > 0).length} of {questions.length} questions have feedback
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => handleSaveReview(false)}
            disabled={saving}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-medium border border-border bg-background hover:bg-muted text-foreground transition-colors cursor-pointer"
          >
            <Save className="w-3.5 h-3.5" />
            Save Draft
          </button>

          <button
            onClick={() => handleSaveReview(true)}
            disabled={saving}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-semibold bg-primary text-primary-foreground hover:bg-primary/90 transition-all shadow-xs cursor-pointer"
          >
            <Send className="w-3.5 h-3.5" />
            Submit Review
          </button>
        </div>
      </div>
    </div>
  );
}
