"use client";

import { useState, useEffect } from "react";
import {
  QuestionType,
  UniversalTypeConfig,
  UniversalAnswerPayload,
  UniversalEvaluationResult,
} from "@/lib/api";
import {
  CheckCircle2,
  XCircle,
  Send,
  Loader2,
  ChevronLeft,
  ChevronRight,
  AlertCircle,
  Info,
} from "lucide-react";

interface UniversalStudentAnswerWorkspaceProps {
  question: {
    id: number;
    order: number;
    title: string;
    statement: string;
    marks: number;
    negative_marks?: number;
    difficulty?: string;
    question_type?: QuestionType | string;
    type_config?: UniversalTypeConfig | any;
  };
  currentAnswer?: UniversalAnswerPayload;
  onAnswerChange: (newPayload: UniversalAnswerPayload, immediateAutosave?: boolean) => void;
  onSubmitAnswer: () => Promise<void>;
  submitting: boolean;
  saveStatus: "saved" | "saving" | "unsaved" | "error";
  lastSubmission?: UniversalEvaluationResult | null;
  onNextQuestion?: () => void;
  onPrevQuestion?: () => void;
  hasNextQuestion?: boolean;
  hasPrevQuestion?: boolean;
}

export default function UniversalStudentAnswerWorkspace({
  question,
  currentAnswer = {},
  onAnswerChange,
  onSubmitAnswer,
  submitting,
  saveStatus,
  lastSubmission,
  onNextQuestion,
  onPrevQuestion,
  hasNextQuestion,
  hasPrevQuestion,
}: UniversalStudentAnswerWorkspaceProps) {
  const qType = (question.question_type as QuestionType) || "coding";
  const config = question.type_config || {};

  // Local state for immediate typing responsiveness
  const [shortText, setShortText] = useState(currentAnswer.text_answer || "");
  const [longText, setLongText] = useState(currentAnswer.text_answer || "");
  const [numericStr, setNumericStr] = useState(
    currentAnswer.numerical_value !== undefined && currentAnswer.numerical_value !== null
      ? String(currentAnswer.numerical_value)
      : ""
  );
  const [blankMap, setBlankMap] = useState<Record<string, string>>(
    currentAnswer.answers || {}
  );

  // Sync when question changes
  useEffect(() => {
    setShortText(currentAnswer.text_answer || "");
    setLongText(currentAnswer.text_answer || "");
    setNumericStr(
      currentAnswer.numerical_value !== undefined && currentAnswer.numerical_value !== null
        ? String(currentAnswer.numerical_value)
        : ""
    );
    setBlankMap(currentAnswer.answers || {});
  }, [question.id, currentAnswer]);

  // Count words in long text
  const wordCount = longText.trim() ? longText.trim().split(/\s+/).length : 0;

  // MCQ Handlers
  const handleSelectMcq = (optId: string) => {
    onAnswerChange({ selected_option_id: optId }, true);
  };

  const handleToggleMulti = (optId: string) => {
    const existing = currentAnswer.selected_option_ids || [];
    const updated = existing.includes(optId)
      ? existing.filter((id) => id !== optId)
      : [...existing, optId];
    onAnswerChange({ selected_option_ids: updated }, true);
  };

  const handleSelectBool = (val: boolean) => {
    onAnswerChange({ selected_boolean: val }, true);
  };

  const handleBlankChange = (blankId: string, val: string) => {
    const updated = { ...blankMap, [blankId]: val };
    setBlankMap(updated);
    onAnswerChange({ answers: updated }, false);
  };

  const handleShortChange = (val: string) => {
    setShortText(val);
    onAnswerChange({ text_answer: val }, false);
  };

  const handleLongChange = (val: string) => {
    setLongText(val);
    onAnswerChange({ text_answer: val }, false);
  };

  const handleNumericChange = (val: string) => {
    setNumericStr(val);
    const parsed = parseFloat(val);
    onAnswerChange(
      { numerical_value: isNaN(parsed) ? null : parsed },
      false
    );
  };

  return (
    <div className="flex-1 flex flex-col min-h-0 bg-[#070b14] overflow-hidden text-xs">
      {/* Workspace Header Toolbar */}
      <div className="h-12 border-b border-[#1e2d47] bg-[#0c1322] px-6 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-3">
          <span className="font-semibold text-slate-200 uppercase tracking-wider text-[11px] flex items-center gap-2">
            Answer Workspace
          </span>
          <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold bg-blue-500/10 text-blue-400 border border-blue-500/20 uppercase">
            {qType.replace("_", " ")}
          </span>
        </div>

        {/* Save Status & Feedback */}
        <div className="flex items-center gap-3">
          {saveStatus === "saving" && (
            <span className="flex items-center gap-1.5 text-slate-400 text-[11px]">
              <Loader2 className="w-3 h-3 animate-spin text-blue-400" /> Saving draft...
            </span>
          )}
          {saveStatus === "saved" && (
            <span className="flex items-center gap-1.5 text-emerald-400 text-[11px] font-semibold">
              <CheckCircle2 className="w-3.5 h-3.5" /> Draft Saved
            </span>
          )}
          {saveStatus === "unsaved" && (
            <span className="flex items-center gap-1.5 text-amber-400 text-[11px]">
              <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse" /> Unsaved draft
            </span>
          )}
          {saveStatus === "error" && (
            <span className="flex items-center gap-1.5 text-rose-400 text-[11px] font-semibold">
              <AlertCircle className="w-3.5 h-3.5" /> Offline — cached locally
            </span>
          )}

          {lastSubmission && (
            <span
              className={`px-2.5 py-0.5 rounded-full text-[10px] font-semibold border ${
                lastSubmission.status === "pending_review"
                  ? "bg-amber-500/10 text-amber-400 border-amber-500/20"
                  : "bg-emerald-500/10 text-emerald-400 border-emerald-500/20"
              }`}
            >
              {lastSubmission.status === "pending_review"
                ? "Answer Submitted (Pending Review)"
                : "Answer Submitted ✓"}
            </span>
          )}
        </div>
      </div>

      {/* Main Interactive Input Area */}
      <div className="flex-1 overflow-y-auto p-6 md:p-8 space-y-6">
        {/* 1. Single Choice / MCQ */}
        {qType === "mcq_single" && (
          <div className="space-y-3 max-w-2xl">
            <h4 className="text-xs font-semibold text-slate-300 mb-2">
              Select one option:
            </h4>
            <div className="space-y-2.5">
              {(config.options || []).map((opt: any, idx: number) => {
                const optId = typeof opt === "string" ? opt : (opt?.id ?? opt?.value ?? String(idx));
                const optText = typeof opt === "string" ? opt : (opt?.text ?? opt?.label ?? String(opt ?? ""));
                const isSelected = Boolean(currentAnswer.selected_option_id) && currentAnswer.selected_option_id === optId;
                return (
                  <div
                    key={optId}
                    onClick={() => handleSelectMcq(optId)}
                    className={`p-4 rounded-xl border flex items-center gap-3.5 transition-all cursor-pointer select-none ${
                      isSelected
                        ? "bg-blue-600/15 border-blue-500 shadow-md shadow-blue-500/10 text-slate-900 dark:text-white"
                        : "bg-[#0c1322] border-[#1e2d47] text-slate-300 hover:border-slate-600 hover:bg-[#0f172a]"
                    }`}
                  >
                    <div
                      className={`w-5 h-5 rounded-full border flex items-center justify-center shrink-0 transition-colors ${
                        isSelected
                          ? "border-blue-500 bg-blue-500 text-white"
                          : "border-slate-600 bg-slate-800"
                      }`}
                    >
                      {isSelected && <div className="w-2 h-2 rounded-full bg-white" />}
                    </div>

                    <span className="font-mono text-slate-500 font-semibold w-6 shrink-0">
                      {String.fromCharCode(65 + idx)}.
                    </span>

                    <span className="text-sm font-medium leading-relaxed">{optText}</span>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* 2. Multiple Select */}
        {qType === "mcq_multi" && (
          <div className="space-y-3 max-w-2xl">
            <div className="flex items-center justify-between mb-1">
              <h4 className="text-xs font-semibold text-slate-300">
                Select all options that apply:
              </h4>
              <span className="text-[10px] text-amber-400 bg-amber-500/10 px-2 py-0.5 rounded border border-amber-500/20">
                Multiple Options Allowed
              </span>
            </div>

            <div className="space-y-2.5">
              {(config.options || []).map((opt: any, idx: number) => {
                const selectedIds = currentAnswer.selected_option_ids || [];
                const isSelected = selectedIds.includes(opt.id);

                return (
                  <div
                    key={opt.id || idx}
                    onClick={() => handleToggleMulti(opt.id)}
                    className={`p-4 rounded-xl border flex items-center gap-3.5 transition-all cursor-pointer select-none ${
                      isSelected
                        ? "bg-amber-500/15 border-amber-500/70 shadow-md shadow-amber-500/10 text-white"
                        : "bg-[#0c1322] border-[#1e2d47] text-slate-300 hover:border-slate-600 hover:bg-[#0f172a]"
                    }`}
                  >
                    <div
                      className={`w-5 h-5 rounded-md border flex items-center justify-center shrink-0 transition-colors ${
                        isSelected
                          ? "border-amber-500 bg-amber-500 text-white"
                          : "border-slate-600 bg-slate-800"
                      }`}
                    >
                      {isSelected && <CheckCircle2 className="w-3.5 h-3.5" />}
                    </div>

                    <span className="font-mono text-slate-500 font-semibold w-6 shrink-0">
                      {String.fromCharCode(65 + idx)}.
                    </span>

                    <span className="text-sm font-medium leading-relaxed">{opt.text}</span>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* 3. True / False */}
        {qType === "true_false" && (
          <div className="space-y-4 max-w-md">
            <h4 className="text-xs font-semibold text-slate-300">
              Select True or False:
            </h4>

            <div className="grid grid-cols-2 gap-4">
              <button
                type="button"
                onClick={() => handleSelectBool(true)}
                className={`p-5 rounded-2xl border flex flex-col items-center justify-center gap-2.5 font-bold transition-all cursor-pointer ${
                  currentAnswer.selected_boolean === true
                    ? "bg-emerald-500/20 border-emerald-500 text-emerald-300 shadow-lg shadow-emerald-950/40"
                    : "bg-[#0c1322] border-[#1e2d47] text-slate-400 hover:border-slate-600 hover:text-slate-200"
                }`}
              >
                <CheckCircle2 className="w-7 h-7 text-emerald-400" />
                <span className="text-sm tracking-wide">TRUE</span>
              </button>

              <button
                type="button"
                onClick={() => handleSelectBool(false)}
                className={`p-5 rounded-2xl border flex flex-col items-center justify-center gap-2.5 font-bold transition-all cursor-pointer ${
                  currentAnswer.selected_boolean === false
                    ? "bg-rose-500/20 border-rose-500 text-rose-300 shadow-lg shadow-rose-950/40"
                    : "bg-[#0c1322] border-[#1e2d47] text-slate-400 hover:border-slate-600 hover:text-slate-200"
                }`}
              >
                <XCircle className="w-7 h-7 text-rose-400" />
                <span className="text-sm tracking-wide">FALSE</span>
              </button>
            </div>
          </div>
        )}

        {/* 4. Fill in the Blank */}
        {qType === "fill_blank" && (
          <div className="space-y-4 max-w-2xl">
            <h4 className="text-xs font-semibold text-slate-300">
              Type the answer for each blank:
            </h4>

            <div className="space-y-3">
              {(config.blanks || [{ id: "blank_1" }]).map((blank: any, idx: number) => {
                const bId = blank.id || blank.blank_id || blank.key || `blank_${idx + 1}`;
                return (
                  <div
                    key={bId}
                    className="p-4 rounded-xl bg-[#0c1322] border border-[#1e2d47] space-y-1.5"
                  >
                    <label className="font-semibold text-emerald-400 block text-xs">
                      Blank #{idx + 1}
                    </label>
                    <input
                      type="text"
                      value={blankMap[bId] || ""}
                      onChange={(e) => handleBlankChange(bId, e.target.value)}
                      placeholder={`Enter answer for Blank #${idx + 1}`}
                      className="w-full px-3.5 py-2.5 bg-[#070b14] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none focus:border-emerald-500 text-xs font-mono"
                    />
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* 5. Short Answer */}
        {qType === "short_answer" && (
          <div className="space-y-3 max-w-2xl">
            <h4 className="text-xs font-semibold text-slate-300">
              Enter your concise response:
            </h4>
            <input
              type="text"
              value={shortText}
              onChange={(e) => handleShortChange(e.target.value)}
              placeholder="Type your short answer..."
              maxLength={1000}
              className="w-full px-4 py-3 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none focus:border-blue-500 text-sm font-mono"
            />
            <p className="text-[10px] text-slate-500 text-right">
              {shortText.length} / 1,000 characters
            </p>
          </div>
        )}

        {/* 6. Long Answer */}
        {qType === "long_answer" && (
          <div className="space-y-3 max-w-3xl">
            <div className="p-3 rounded-xl bg-indigo-500/10 border border-indigo-500/20 flex items-center gap-2 text-indigo-300 text-xs">
              <Info className="w-4 h-4 shrink-0 text-indigo-400" />
              <span>
                <strong>Subjective Question:</strong> Your written answer will be reviewed and scored manually by the instructor.
              </span>
            </div>

            <div className="flex items-center justify-between text-xs text-slate-400">
              <h4 className="font-semibold text-slate-300">Detailed Answer:</h4>
              <span className="font-mono">
                Words: <strong className="text-indigo-400">{wordCount}</strong>
                {config.min_words ? ` (Target: ${config.min_words} – ${config.max_words || 500} words)` : ""}
              </span>
            </div>

            <textarea
              rows={9}
              value={longText}
              onChange={(e) => handleLongChange(e.target.value)}
              placeholder="Write your comprehensive solution here..."
              maxLength={20000}
              className="w-full p-4 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none focus:border-indigo-500 text-xs leading-relaxed font-sans"
            />
          </div>
        )}

        {/* 7. Numerical */}
        {qType === "numerical" && (
          <div className="space-y-3 max-w-md">
            <h4 className="text-xs font-semibold text-slate-300">
              Enter your calculated numerical result:
            </h4>

            <div className="flex items-center gap-2">
              <input
                type="number"
                step="any"
                value={numericStr}
                onChange={(e) => handleNumericChange(e.target.value)}
                placeholder="e.g. 42.5"
                className="flex-1 px-4 py-3 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none focus:border-orange-500 text-sm font-mono"
              />
              {config.unit && (
                <span className="px-3.5 py-3 rounded-xl bg-[#0c1322] border border-[#1e2d47] text-slate-300 font-mono font-semibold text-xs">
                  {config.unit}
                </span>
              )}
            </div>
            <p className="text-[11px] text-slate-500">
              Decimal numbers and negative values are permitted.
            </p>
          </div>
        )}
      </div>

      {/* Action Footer Bar */}
      <div className="h-14 border-t border-[#1e2d47] bg-[#0c1322] px-6 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-2">
          {hasPrevQuestion && (
            <button
              type="button"
              onClick={onPrevQuestion}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-[#1e2d47] bg-[#070b14] text-slate-300 hover:text-white hover:border-slate-500 text-xs font-medium transition-colors cursor-pointer"
            >
              <ChevronLeft className="w-3.5 h-3.5" /> Previous
            </button>
          )}
        </div>

        <div className="flex items-center gap-3">
          <button
            type="button"
            disabled={submitting}
            onClick={onSubmitAnswer}
            className="flex items-center gap-2 px-5 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white transition-all shadow-md shadow-emerald-950/40 cursor-pointer disabled:opacity-50"
          >
            {submitting ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" /> Submitting Answer...
              </>
            ) : (
              <>
                <Send className="w-3.5 h-3.5" /> Submit Response
              </>
            )}
          </button>

          {hasNextQuestion && (
            <button
              type="button"
              onClick={onNextQuestion}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-[#1e2d47] bg-[#070b14] text-slate-300 hover:text-white hover:border-slate-500 text-xs font-medium transition-colors cursor-pointer"
            >
              Next <ChevronRight className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
