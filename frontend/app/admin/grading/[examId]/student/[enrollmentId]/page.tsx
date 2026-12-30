"use client";

/**
 * Faculty Grading Workspace — Student Grading Detail
 *
 * The main grading interface. Shows question-by-question review with:
 * - Student's submitted answer
 * - Auto-score (if evaluated)
 * - Manual grade input (for long-answer)
 * - Score adjustment (+/-) with reason for auto-scored questions
 * - Audit trail drawer
 * - Result lock protection (read-only when locked for normal faculty)
 */

import React, { useState, useEffect, useCallback, useRef } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useAuthStore } from "@/lib/store";
import {
  gradingApi,
  GradingStudentDetail,
  GradingQuestionReview,
  GradingAuditEntry,
} from "@/lib/api";
import toast from "react-hot-toast";
import {
  ArrowLeft, ClipboardCheck, Lock, AlertTriangle, CheckCircle2,
  PenLine, RefreshCw, ChevronDown, ChevronUp, History, X,
  Shield, Minus, Plus, Save, Globe,
  Clock, FileText,
} from "lucide-react";
import { cn } from "@/lib/utils";

// ─── Types ───────────────────────────────────────────────────────────────────

type QuestionCardMode = "view" | "grade" | "adjust";

interface GradeFormState {
  manual_score: string;
  adjustment_delta: string;
  reason: string;
  faculty_notes: string;
}

// ─── Helper functions & components ────────────────────────────────────────────

function formatScore(val: number | string | null | undefined, decimals = 1): string {
  if (val === null || val === undefined || val === "") return "—";
  const num = typeof val === "number" ? val : parseFloat(String(val));
  return isNaN(num) ? "—" : num.toFixed(decimals);
}

function ScorePill({ score, max, label }: { score: number | string | null | undefined; max: number | string; label?: string }) {
  if (score === null || score === undefined || score === "") return <span className="text-xs text-muted-foreground">—</span>;
  const numScore = typeof score === "number" ? score : parseFloat(String(score));
  const numMax = typeof max === "number" ? max : parseFloat(String(max)) || 1;
  if (isNaN(numScore)) return <span className="text-xs text-muted-foreground">—</span>;
  const pct = Math.round((numScore / numMax) * 100);
  const color = pct >= 70 ? "text-emerald-600 dark:text-emerald-400" : pct >= 40 ? "text-amber-600 dark:text-amber-400" : "text-rose-600 dark:text-rose-400";
  return (
    <span className={cn("text-sm font-bold", color)}>
      {numScore.toFixed(1)}<span className="text-muted-foreground font-normal text-xs">/{max}</span>
      {label && <span className="ml-1 text-[10px] text-muted-foreground font-normal">{label}</span>}
    </span>
  );
}

function VerdictBadge({ verdict }: { verdict: string | null }) {
  if (!verdict) return null;
  const map: Record<string, string> = {
    CORRECT:         "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/25",
    ACCEPTED:        "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/25",
    WRONG_ANSWER:    "bg-rose-500/15 text-rose-600 dark:text-rose-400 border-rose-500/25",
    PARTIAL:         "bg-amber-500/15 text-amber-600 dark:text-amber-400 border-amber-500/25",
    MANUAL_REVIEW:   "bg-purple-500/15 text-purple-600 dark:text-purple-400 border-purple-500/25",
    UNANSWERED:      "bg-slate-400/15 text-slate-500 border-slate-400/25",
    PENDING:         "bg-sky-400/15 text-sky-500 border-sky-400/25",
  };
  const cls = map[verdict] ?? "bg-muted text-muted-foreground border-border";
  return (
    <span className={cn("inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold border", cls)}>
      {verdict.replace("_", " ")}
    </span>
  );
}

function AnswerDisplay({ q }: { q: GradingQuestionReview }) {
  const payload = q.answer_payload;
  if (!payload) return <p className="text-sm text-muted-foreground italic">No answer submitted.</p>;

  if (q.question_type === "long_answer" || q.question_type === "short_answer") {
    return (
      <div className="prose prose-sm dark:prose-invert max-w-none">
        <p className="whitespace-pre-wrap text-sm">{payload.text_answer || <em className="text-muted-foreground">Empty answer</em>}</p>
      </div>
    );
  }
  if (q.question_type === "mcq_single") {
    return (
      <p className="text-sm">
        <span className="font-medium">Selected:</span>{" "}
        <span className="font-mono text-primary">{payload.selected_option_id ?? "—"}</span>
      </p>
    );
  }
  if (q.question_type === "mcq_multi") {
    const ids = payload.selected_option_ids ?? [];
    return (
      <p className="text-sm">
        <span className="font-medium">Selected:</span>{" "}
        {ids.length ? ids.join(", ") : <em className="text-muted-foreground">None</em>}
      </p>
    );
  }
  if (q.question_type === "true_false") {
    return (
      <p className="text-sm">
        <span className="font-medium">Answer:</span>{" "}
        <span className="font-mono">{payload.selected_boolean === null ? "—" : payload.selected_boolean ? "True" : "False"}</span>
      </p>
    );
  }
  if (q.question_type === "numerical") {
    return (
      <p className="text-sm">
        <span className="font-medium">Value:</span>{" "}
        <span className="font-mono">{payload.numerical_value ?? "—"}</span>
      </p>
    );
  }
  if (q.question_type === "coding") {
    return (
      <div>
        <p className="text-xs font-medium text-muted-foreground mb-1">Language: {payload.language ?? "—"}</p>
        <pre className="text-xs bg-muted/40 border border-border rounded-lg p-3 overflow-x-auto whitespace-pre-wrap max-h-48">
          {payload.code || "— No code submitted —"}
        </pre>
      </div>
    );
  }
  if (q.question_type === "fill_blank") {
    const answers = payload.answers ?? {};
    return (
      <div className="space-y-1">
        {Object.entries(answers).map(([k, v]) => (
          <p key={k} className="text-sm">
            <span className="font-mono text-muted-foreground">Blank {k}:</span>{" "}
            <span>{String(v)}</span>
          </p>
        ))}
      </div>
    );
  }
  return <pre className="text-xs bg-muted/40 rounded p-2 overflow-auto">{JSON.stringify(payload, null, 2)}</pre>;
}

// ─── Audit Drawer ──────────────────────────────────────────────────────────

function AuditDrawer({
  submissionId, onClose,
}: { submissionId: number; onClose: () => void }) {
  const [logs, setLogs] = useState<GradingAuditEntry[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    gradingApi.auditHistory(submissionId)
      .then((res) => setLogs((res.data as any).data ?? []))
      .catch(() => toast.error("Failed to load audit history."))
      .finally(() => setLoading(false));
  }, [submissionId]);

  const actionLabels: Record<string, string> = {
    manual_grade:    "Manual Grade",
    score_adjustment: "Score Adjustment",
    grace_mark:       "Grace Mark",
    override_locked:  "Admin Override",
    reset_to_auto:    "Reset to Auto",
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={onClose} />
      <div className="relative w-full max-w-md bg-background border-l border-border shadow-2xl flex flex-col h-full">
        <div className="flex items-center justify-between p-5 border-b border-border">
          <h2 className="font-semibold flex items-center gap-2">
            <History className="h-4 w-4 text-primary" /> Grading Audit History
          </h2>
          <button onClick={onClose} className="text-muted-foreground hover:text-foreground cursor-pointer transition-colors">
            <X className="h-5 w-5" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-5 space-y-3">
          {loading ? (
            <div className="flex items-center justify-center py-8">
              <div className="h-6 w-6 rounded-full border-2 border-primary border-t-transparent animate-spin" />
            </div>
          ) : logs.length === 0 ? (
            <div className="text-center text-muted-foreground py-8">
              <History className="h-10 w-10 mx-auto mb-2 opacity-30" />
              <p className="text-sm">No grading actions recorded yet.</p>
            </div>
          ) : (
            logs.map((log) => (
              <div key={log.id} className="bg-card/60 border border-border/50 rounded-xl p-4 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className={cn(
                    "inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold border",
                    log.action_type === "override_locked"
                      ? "bg-rose-500/15 text-rose-600 dark:text-rose-400 border-rose-500/25"
                      : log.action_type === "grace_mark"
                      ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/25"
                      : "bg-sky-500/15 text-sky-600 dark:text-sky-400 border-sky-500/25"
                  )}>
                    {actionLabels[log.action_type] ?? log.action_type}
                  </span>
                  <span className="text-[10px] text-muted-foreground">
                    {new Date(log.timestamp).toLocaleString("en-IN")}
                  </span>
                </div>
                <div className="flex items-center gap-3 text-xs">
                  <span className="text-muted-foreground">Score:</span>
                  <span>{formatScore(log.old_score)}</span>
                  <span className="text-muted-foreground">→</span>
                  <span className="font-bold text-primary">{formatScore(log.new_score)}</span>
                </div>
                <p className="text-xs text-muted-foreground">
                  <span className="font-medium text-foreground">Reason:</span> {log.reason}
                </p>
                <p className="text-[10px] text-muted-foreground">
                  By <span className="font-semibold">{log.performed_by_name}</span>
                </p>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}

// ─── Question Card ──────────────────────────────────────────────────────────

function QuestionCard({
  q, canModify, isAdmin, onGraded,
}: {
  q: GradingQuestionReview;
  canModify: boolean;
  isAdmin: boolean;
  onGraded: () => void;
}) {
  const [expanded, setExpanded] = useState(q.requires_manual_review || q.is_manually_graded);
  const [mode, setMode] = useState<QuestionCardMode>("view");
  const [form, setForm] = useState<GradeFormState>({
    manual_score: q.manual_score?.toString() ?? "",
    adjustment_delta: q.adjustment_delta?.toString() ?? "0",
    reason: "",
    faculty_notes: q.faculty_notes ?? "",
  });
  const [saving, setSaving] = useState(false);
  const [auditId, setAuditId] = useState<number | null>(null);

  const isManualReview =
    q.question_type === "long_answer" ||
    q.question_type === "subjective" ||
    q.question_type === "short_answer" ||
    q.requires_manual_review;
  const isAutoEval = !isManualReview && q.submission_id !== null;

  // Base score: for manually graded / subjective question, base is manual_score.
  // For auto-graded question, base is original_auto_score ?? auto_score.
  const baseScoreNum = isManualReview
    ? Number(q.manual_score ?? q.final_score ?? 0)
    : Number(q.original_auto_score ?? q.auto_score ?? 0);
  const maxMarksNum = Number(q.marks);
  const minAllowedDelta = -baseScoreNum;
  const maxAllowedDelta = maxMarksNum - baseScoreNum;

  const currentDeltaNum = parseFloat(form.adjustment_delta);
  const isDeltaNaN = isNaN(currentDeltaNum);
  const proposedFinalScore = isDeltaNaN ? baseScoreNum : baseScoreNum + currentDeltaNum;

  let deltaValidationError: string | null = null;
  if (!isDeltaNaN) {
    if (proposedFinalScore > maxMarksNum) {
      deltaValidationError = `Adjustment would produce ${proposedFinalScore}/${maxMarksNum}. Maximum allowed final score is ${maxMarksNum}.`;
    } else if (proposedFinalScore < 0) {
      deltaValidationError = `Adjustment would produce ${proposedFinalScore}/${maxMarksNum}. Minimum allowed final score is 0.`;
    }
  }

  const handleSave = async () => {
    if (!form.reason.trim()) {
      toast.error("A reason is required for all grading actions.");
      return;
    }
    if (!q.submission_id) {
      toast.error("No submission to grade.");
      return;
    }
    if (mode === "adjust" && deltaValidationError) {
      toast.error(deltaValidationError);
      return;
    }
    setSaving(true);
    try {
      if (mode === "grade" && isManualReview) {
        const score = parseFloat(form.manual_score);
        if (isNaN(score) || score < 0 || score > maxMarksNum) {
          throw new Error(`Score must be between 0 and ${maxMarksNum}`);
        }
        const endpoint = isAdmin && !canModify
          ? gradingApi.overrideGrade
          : gradingApi.manualGrade;
        await endpoint(q.submission_id, {
          manual_score: score,
          reason: form.reason,
          faculty_notes: form.faculty_notes,
        });
        toast.success("Score saved successfully.");
      } else if (mode === "adjust") {
        const delta = parseFloat(form.adjustment_delta);
        if (isNaN(delta)) throw new Error("Invalid delta");
        await gradingApi.adjustScore(q.submission_id, {
          adjustment_delta: delta,
          reason: form.reason,
          faculty_notes: form.faculty_notes,
        });
        toast.success("Score adjustment saved.");
      }
      onGraded();
      setMode("view");
      setForm((f) => ({ ...f, reason: "" }));
    } catch (err: any) {
      let detail = "Failed to save grade.";
      const errData = err?.response?.data;
      if (errData?.errors) {
        if (typeof errData.errors === "string") {
          detail = errData.errors;
        } else if (typeof errData.errors === "object") {
          const msgs = Object.entries(errData.errors).map(([k, v]) => {
            const text = Array.isArray(v) ? v.join(" ") : String(v);
            return k === "detail" ? text : `${k}: ${text}`;
          });
          detail = msgs.join(" | ");
        }
      } else if (errData?.message) {
        detail = errData.message;
      } else if (err?.message) {
        detail = err.message;
      }
      toast.error(detail);
    } finally {
      setSaving(false);
    }
  };

  const borderColor = q.requires_manual_review && !q.is_manually_graded
    ? "border-rose-500/40"
    : q.is_manually_graded
    ? "border-emerald-500/30"
    : "border-border/50";

  return (
    <div className={cn("bg-card/60 rounded-xl border transition-colors", borderColor)}>
      {/* Card header */}
      <button
        onClick={() => setExpanded(!expanded)}
        className="w-full flex items-center justify-between gap-3 p-4 text-left cursor-pointer"
      >
        <div className="flex items-center gap-3 min-w-0">
          <span className="shrink-0 flex h-7 w-7 items-center justify-center rounded-lg bg-primary/10 text-primary text-xs font-bold">
            Q{q.question_order}
          </span>
          <div className="min-w-0">
            <p className="text-sm font-semibold truncate">{q.question_title}</p>
            <div className="flex items-center gap-2 flex-wrap mt-0.5">
              <span className="text-[10px] text-muted-foreground capitalize">{q.question_type.replace("_", " ")}</span>
              <span className="text-[10px] text-muted-foreground">• {q.marks} marks</span>
              <VerdictBadge verdict={q.verdict} />
              {q.requires_manual_review && !q.is_manually_graded && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-rose-500/15 text-rose-600 dark:text-rose-400 border border-rose-500/25">
                  <PenLine className="h-2.5 w-2.5" /> Needs Grading
                </span>
              )}
              {q.is_manually_graded && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20">
                  <CheckCircle2 className="h-2.5 w-2.5" /> Graded
                </span>
              )}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-3 shrink-0">
          {/* Score column */}
          <div className="text-right hidden sm:block">
            {q.final_score !== null ? (
              <ScorePill score={q.final_score} max={q.marks} label={q.is_manually_graded ? "(manual)" : ""} />
            ) : q.auto_score !== null ? (
              <ScorePill score={q.auto_score} max={q.marks} label="(auto)" />
            ) : (
              <span className="text-xs text-muted-foreground">Not scored</span>
            )}
          </div>
          {expanded ? <ChevronUp className="h-4 w-4 text-muted-foreground" /> : <ChevronDown className="h-4 w-4 text-muted-foreground" />}
        </div>
      </button>

      {/* Expanded content */}
      {expanded && (
        <div className="px-4 pb-4 space-y-4 border-t border-border/30 pt-4">
          {/* Score summary row */}
          <div className="grid grid-cols-3 gap-3 bg-muted/20 rounded-xl p-3 text-center">
            {isManualReview ? (
              <>
                <div>
                  <p className="text-[10px] text-muted-foreground uppercase tracking-wide">Manual Grade</p>
                  <p className="text-sm font-bold mt-0.5">
                    {q.manual_score !== null && q.manual_score !== undefined
                      ? formatScore(q.manual_score)
                      : q.is_manually_graded && q.final_score !== null && q.final_score !== undefined
                      ? formatScore(q.final_score)
                      : "—"}
                    <span className="text-xs font-normal text-muted-foreground">/{q.marks}</span>
                  </p>
                </div>
                <div>
                  <p className="text-[10px] text-muted-foreground uppercase tracking-wide">Adjustment</p>
                  <p className={cn("text-sm font-bold mt-0.5",
                    q.adjustment_delta === null || q.adjustment_delta === undefined || Number(q.adjustment_delta) === 0
                      ? "text-muted-foreground"
                      : Number(q.adjustment_delta) > 0 ? "text-emerald-500" : "text-rose-500"
                  )}>
                    {q.adjustment_delta !== null && q.adjustment_delta !== undefined
                      ? (Number(q.adjustment_delta) > 0 ? "+" : "") + formatScore(q.adjustment_delta)
                      : "0.0"}
                  </p>
                </div>
                <div>
                  <p className="text-[10px] text-muted-foreground uppercase tracking-wide">Final Score</p>
                  <p className="text-sm font-bold mt-0.5 text-primary">
                    {q.final_score !== null && q.final_score !== undefined ? formatScore(q.final_score) : "—"}
                    <span className="text-xs font-normal text-muted-foreground">/{q.marks}</span>
                  </p>
                </div>
              </>
            ) : (
              <>
                <div>
                  <p className="text-[10px] text-muted-foreground uppercase tracking-wide">Auto Score</p>
                  <p className="text-sm font-bold mt-0.5">
                    {formatScore(q.original_auto_score ?? q.auto_score ?? 0)}
                    <span className="text-xs font-normal text-muted-foreground">/{q.marks}</span>
                  </p>
                </div>
                <div>
                  <p className="text-[10px] text-muted-foreground uppercase tracking-wide">Adjustment</p>
                  <p className={cn("text-sm font-bold mt-0.5",
                    q.adjustment_delta === null || q.adjustment_delta === undefined || Number(q.adjustment_delta) === 0
                      ? "text-muted-foreground"
                      : Number(q.adjustment_delta) > 0 ? "text-emerald-500" : "text-rose-500"
                  )}>
                    {q.adjustment_delta !== null && q.adjustment_delta !== undefined
                      ? (Number(q.adjustment_delta) > 0 ? "+" : "") + formatScore(q.adjustment_delta)
                      : "0.0"}
                  </p>
                </div>
                <div>
                  <p className="text-[10px] text-muted-foreground uppercase tracking-wide">Final Score</p>
                  <p className="text-sm font-bold mt-0.5 text-primary">
                    {formatScore(q.final_score ?? q.auto_score ?? 0)}
                    <span className="text-xs font-normal text-muted-foreground">/{q.marks}</span>
                  </p>
                </div>
              </>
            )}
          </div>

          {/* Answer display */}
          <div>
            <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wide mb-2">
              Student Answer
            </p>
            <div className="bg-muted/20 border border-border/40 rounded-xl p-3">
              <AnswerDisplay q={q} />
            </div>
          </div>

          {/* Faculty notes (read mode) */}
          {q.faculty_notes && mode === "view" && (
            <div className="bg-sky-500/5 border border-sky-500/20 rounded-xl p-3">
              <p className="text-[10px] font-semibold text-sky-600 dark:text-sky-400 uppercase tracking-wide mb-1">Faculty Notes</p>
              <p className="text-xs whitespace-pre-wrap">{q.faculty_notes}</p>
              {q.reviewed_by_name && (
                <p className="text-[10px] text-muted-foreground mt-1.5">
                  Graded by <span className="font-semibold">{q.reviewed_by_name}</span>
                  {q.reviewed_at && ` on ${new Date(q.reviewed_at).toLocaleString("en-IN")}`}
                </p>
              )}
            </div>
          )}

          {/* Action buttons (view mode) */}
          {mode === "view" && canModify && q.submission_id && (
            <div className="flex flex-wrap gap-2">
              {isManualReview && (
                <button
                  onClick={() => {
                    setForm((f) => ({
                      ...f,
                      manual_score: q.manual_score?.toString() ?? q.final_score?.toString() ?? "",
                    }));
                    setMode("grade");
                  }}
                  className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-primary/10 text-primary border border-primary/25 rounded-lg hover:bg-primary/20 transition-colors cursor-pointer"
                >
                  <PenLine className="h-3.5 w-3.5" />
                  {q.is_manually_graded ? "Edit Grade" : "Grade Answer"}
                </button>
              )}
              {(isAutoEval || (isManualReview && (q.is_manually_graded || q.manual_score !== null))) && (
                <button
                  onClick={() => {
                    setForm((f) => ({
                      ...f,
                      adjustment_delta: q.adjustment_delta !== null && q.adjustment_delta !== undefined ? String(q.adjustment_delta) : "0",
                    }));
                    setMode("adjust");
                  }}
                  className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-amber-500/10 text-amber-700 dark:text-amber-400 border border-amber-500/25 rounded-lg hover:bg-amber-500/20 transition-colors cursor-pointer"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Adjust Score
                </button>
              )}
              {q.submission_id && (
                <button
                  onClick={() => setAuditId(q.submission_id)}
                  className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-muted-foreground border border-border rounded-lg hover:bg-muted/50 transition-colors cursor-pointer"
                >
                  <History className="h-3.5 w-3.5" /> Audit Trail
                </button>
              )}
            </div>
          )}

          {/* Admin override when locked */}
          {mode === "view" && !canModify && isAdmin && q.submission_id && (
            <button
              onClick={() => setMode("grade")}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-rose-500/10 text-rose-700 dark:text-rose-400 border border-rose-500/25 rounded-lg hover:bg-rose-500/20 transition-colors cursor-pointer"
            >
              <ShieldAlert className="h-3.5 w-3.5" /> Admin Override Grade
            </button>
          )}

          {/* Grade form */}
          {(mode === "grade" || mode === "adjust") && (
            <div className="space-y-3 bg-muted/20 border border-border/50 rounded-xl p-4">
              <div className="flex items-center justify-between">
                <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  {mode === "grade" ? (isAdmin && !canModify ? "Admin Override Grade" : "Manual Grade") : "Score Adjustment"}
                </p>
                <button
                  onClick={() => { setMode("view"); }}
                  className="text-muted-foreground hover:text-foreground cursor-pointer transition-colors"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              {mode === "grade" ? (
                <div>
                  <label className="block text-xs font-medium mb-1">
                    Score <span className="text-muted-foreground">(0 – {q.marks})</span>
                  </label>
                  <input
                    id={`grade-score-${q.question_id}`}
                    type="number"
                    min={0}
                    max={maxMarksNum}
                    step={0.5}
                    value={form.manual_score}
                    onChange={(e) => setForm((f) => ({ ...f, manual_score: e.target.value }))}
                    placeholder={`0 – ${q.marks}`}
                    className="w-full px-3 py-2 text-sm bg-background border border-border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/30 transition"
                  />
                </div>
              ) : (
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label className="text-xs font-medium">
                      Adjustment (+/−)
                      <span className="text-muted-foreground ml-1">
                        Current Base Score: {formatScore(baseScoreNum)}/{q.marks}
                      </span>
                    </label>
                    <span className="text-[11px] text-muted-foreground">
                      Allowed: {minAllowedDelta <= 0 ? minAllowedDelta : `+${minAllowedDelta}`} to {maxAllowedDelta >= 0 ? `+${maxAllowedDelta}` : maxAllowedDelta}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        const next = Math.max(minAllowedDelta, (parseFloat(form.adjustment_delta) || 0) - 0.5);
                        setForm((f) => ({ ...f, adjustment_delta: String(next) }));
                      }}
                      className="h-9 w-9 flex items-center justify-center border border-border rounded-lg bg-background hover:bg-muted/50 cursor-pointer transition-colors"
                    >
                      <Minus className="h-3.5 w-3.5" />
                    </button>
                    <input
                      id={`adjust-delta-${q.question_id}`}
                      type="number"
                      step={0.5}
                      min={minAllowedDelta}
                      max={maxAllowedDelta}
                      value={form.adjustment_delta}
                      onChange={(e) => setForm((f) => ({ ...f, adjustment_delta: e.target.value }))}
                      className={cn(
                        "flex-1 px-3 py-2 text-sm text-center bg-background border rounded-lg focus:outline-none focus:ring-2 transition",
                        deltaValidationError
                          ? "border-rose-500 focus:ring-rose-500/30 text-rose-500"
                          : "border-border focus:ring-primary/30"
                      )}
                    />
                    <button
                      type="button"
                      onClick={() => {
                        const next = Math.min(maxAllowedDelta, (parseFloat(form.adjustment_delta) || 0) + 0.5);
                        setForm((f) => ({ ...f, adjustment_delta: String(next) }));
                      }}
                      className="h-9 w-9 flex items-center justify-center border border-border rounded-lg bg-background hover:bg-muted/50 cursor-pointer transition-colors"
                    >
                      <Plus className="h-3.5 w-3.5" />
                    </button>
                  </div>

                  {/* Inline Error or Real-Time Preview */}
                  {deltaValidationError ? (
                    <p className="text-xs text-rose-500 font-medium mt-1.5 flex items-center gap-1">
                      <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                      {deltaValidationError}
                    </p>
                  ) : (
                    !isDeltaNaN && (
                      <p className="text-xs text-muted-foreground mt-1">
                        Final Score Preview: <span className="font-bold text-foreground">{formatScore(proposedFinalScore)}/{q.marks}</span>
                      </p>
                    )
                  )}
                </div>
              )}

              {/* Reason (mandatory) */}
              <div>
                <label className="block text-xs font-medium mb-1">
                  Reason <span className="text-rose-500">*</span>
                </label>
                <textarea
                  id={`grade-reason-${q.question_id}`}
                  rows={2}
                  value={form.reason}
                  onChange={(e) => setForm((f) => ({ ...f, reason: e.target.value }))}
                  placeholder="Mandatory: explain why you are setting this score..."
                  className="w-full px-3 py-2 text-sm bg-background border border-border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/30 transition resize-none"
                />
              </div>

              {/* Faculty notes (optional) */}
              <div>
                <label className="block text-xs font-medium mb-1">
                  Faculty Notes <span className="text-muted-foreground">(visible in audit)</span>
                </label>
                <textarea
                  id={`grade-notes-${q.question_id}`}
                  rows={2}
                  value={form.faculty_notes}
                  onChange={(e) => setForm((f) => ({ ...f, faculty_notes: e.target.value }))}
                  placeholder="Optional notes about this submission..."
                  className="w-full px-3 py-2 text-sm bg-background border border-border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/30 transition resize-none"
                />
              </div>

              <div className="flex gap-2 pt-1">
                <button
                  onClick={handleSave}
                  disabled={saving || !form.reason.trim() || (mode === "adjust" && (isDeltaNaN || deltaValidationError !== null))}
                  className="flex items-center gap-1.5 px-4 py-2 text-xs font-semibold bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 disabled:opacity-50 disabled:cursor-not-allowed transition-colors cursor-pointer"
                >
                  {saving ? <RefreshCw className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
                  {saving ? "Saving..." : mode === "adjust" ? "Save Adjustment" : "Save Grade"}
                </button>
                <button
                  onClick={() => setMode("view")}
                  className="px-4 py-2 text-xs font-medium border border-border rounded-lg hover:bg-muted/50 transition-colors cursor-pointer"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Audit drawer */}
      {auditId !== null && (
        <AuditDrawer submissionId={auditId} onClose={() => setAuditId(null)} />
      )}
    </div>
  );
}

// ─── Main page ────────────────────────────────────────────────────────────────

function ShieldAlert(props: any) {
  return <Shield {...props} />;
}

export default function GradingStudentDetailPage() {
  const { examId, enrollmentId } = useParams<{ examId: string; enrollmentId: string }>();
  const { user } = useAuthStore();
  const isAdmin = user?.role === "admin";

  const [detail, setDetail] = useState<GradingStudentDetail | null>(null);
  const [loading, setLoading] = useState(true);

  const eid = Number(examId);
  const erid = Number(enrollmentId);

  const fetchDetail = useCallback(async () => {
    setLoading(true);
    try {
      const res = await gradingApi.studentResultDetail(eid, erid);
      setDetail((res.data as any).data);
    } catch (err: any) {
      if (err?.response?.status === 403) {
        toast.error("You are not authorized to view this student's results.");
      } else {
        toast.error("Failed to load student result.");
      }
    } finally {
      setLoading(false);
    }
  }, [eid, erid]);

  useEffect(() => { fetchDetail(); }, [fetchDetail]);

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="h-8 w-8 rounded-full border-2 border-primary border-t-transparent animate-spin" />
      </div>
    );
  }

  if (!detail) {
    return (
      <div className="flex flex-col items-center justify-center h-64 text-center text-muted-foreground">
        <AlertTriangle className="h-10 w-10 mb-3 opacity-40" />
        <p className="font-semibold">Could not load result</p>
        <p className="text-sm">You may not have access to this student's data.</p>
        <Link href={`/admin/grading/${eid}`} className="mt-4 text-sm text-primary hover:underline">
          ← Back to results list
        </Link>
      </div>
    );
  }

  const pendingCount = detail.questions.filter((q) => q.requires_manual_review && !q.is_manually_graded).length;
  const gradedCount = detail.questions.filter((q) => q.is_manually_graded).length;
  const isLocked = detail.result_lock_status !== "open";
  const canModify = detail.can_modify;

  return (
    <div className="space-y-6 max-w-4xl mx-auto">
      {/* Breadcrumb */}
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Link href="/admin/grading" className="hover:text-foreground transition-colors">
          Grading Workspace
        </Link>
        <span>/</span>
        <Link href={`/admin/grading/${eid}`} className="hover:text-foreground transition-colors flex items-center gap-1">
          <ArrowLeft className="h-3.5 w-3.5" /> Exam Results
        </Link>
        <span>/</span>
        <span className="text-foreground font-medium truncate">{detail.student_name}</span>
      </div>

      {/* Student header */}
      <div className="bg-card/60 border border-border/50 rounded-2xl p-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-lg font-bold">{detail.student_name}</h1>
              {detail.result_lock_status === "published" && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border border-emerald-500/25">
                  <Globe className="h-2.5 w-2.5" /> Published
                </span>
              )}
              {detail.result_lock_status === "locked" && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-500/15 text-amber-600 dark:text-amber-400 border border-amber-500/25">
                  <Lock className="h-2.5 w-2.5" /> Locked
                </span>
              )}
            </div>
            <div className="flex items-center gap-3 mt-1 text-xs text-muted-foreground flex-wrap">
              <span>{detail.student_email}</span>
              {detail.roll_number && <span>Roll: {detail.roll_number}</span>}
              <span className="capitalize">{detail.enrollment_status}</span>
            </div>
          </div>

          {/* Score summary */}
          <div className="text-right">
            <p className="text-3xl font-black text-primary">
              {formatScore(detail.final_score ?? detail.computed_total_final)}
            </p>
            <p className="text-xs text-muted-foreground">out of {detail.max_score}</p>
            <div className="h-2 bg-border/50 rounded-full w-32 mt-2 overflow-hidden">
              <div
                className="h-full bg-primary rounded-full transition-all"
                style={{
                  width: `${Math.min(100, ((Number(detail.final_score ?? detail.computed_total_final) || 0) / (Number(detail.max_score) || 1)) * 100)}%`,
                }}
              />
            </div>
          </div>
        </div>

        {/* Progress pills */}
        <div className="flex flex-wrap gap-2 mt-4">
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium bg-muted/50 border border-border/50">
            <FileText className="h-3 w-3" /> {detail.questions.length} questions
          </span>
          {pendingCount > 0 && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium bg-rose-500/10 text-rose-600 dark:text-rose-400 border border-rose-500/20">
              <PenLine className="h-3 w-3" /> {pendingCount} pending grade
            </span>
          )}
          {gradedCount > 0 && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20">
              <CheckCircle2 className="h-3 w-3" /> {gradedCount} manually graded
            </span>
          )}
          {isLocked && !canModify && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium bg-amber-500/10 text-amber-700 dark:text-amber-400 border border-amber-500/20">
              <Lock className="h-3 w-3" /> Read-only (results locked)
            </span>
          )}
        </div>
      </div>

      {/* Lock warning for faculty */}
      {isLocked && !canModify && !isAdmin && (
        <div className="flex items-start gap-3 bg-amber-500/10 border border-amber-500/25 rounded-xl p-4">
          <Lock className="h-4 w-4 text-amber-600 dark:text-amber-400 mt-0.5 shrink-0" />
          <div>
            <p className="text-sm font-semibold text-amber-700 dark:text-amber-400">Results are locked</p>
            <p className="text-xs text-muted-foreground mt-0.5">
              The administrator has locked results for this exam. No further grade changes can be made.
            </p>
          </div>
        </div>
      )}

      {/* Admin notice when locked */}
      {isLocked && isAdmin && (
        <div className="flex items-start gap-3 bg-rose-500/10 border border-rose-500/20 rounded-xl p-4">
          <Shield className="h-4 w-4 text-rose-600 dark:text-rose-400 mt-0.5 shrink-0" />
          <div>
            <p className="text-sm font-semibold text-rose-700 dark:text-rose-400">Results Locked — Admin Override Available</p>
            <p className="text-xs text-muted-foreground mt-0.5">
              As Chief Administrator you can still override grades. All overrides are permanently recorded in the audit trail.
            </p>
          </div>
        </div>
      )}

      {/* Refresh */}
      <div className="flex justify-between items-center">
        <h2 className="text-sm font-semibold text-muted-foreground uppercase tracking-wide">Questions</h2>
        <button
          onClick={fetchDetail}
          disabled={loading}
          className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-card border border-border rounded-lg hover:bg-muted/50 transition-colors cursor-pointer"
        >
          <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
          Refresh
        </button>
      </div>

      {/* Question cards */}
      <div className="space-y-3">
        {detail.questions.map((q) => (
          <QuestionCard
            key={q.question_id}
            q={q}
            canModify={canModify}
            isAdmin={isAdmin}
            onGraded={fetchDetail}
          />
        ))}
      </div>
    </div>
  );
}
