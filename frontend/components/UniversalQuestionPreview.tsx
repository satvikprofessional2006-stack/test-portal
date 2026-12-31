"use client";

import { useState } from "react";
import {
  QuestionType,
  QuestionDifficulty,
  UniversalTypeConfig,
} from "@/lib/api";
import {
  CheckSquare,
  ListOrdered,
  ToggleLeft,
  FormInput,
  FileText,
  AlignLeft,
  Hash,
  Code2,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  Eye,
  EyeOff,
  HelpCircle,
} from "lucide-react";

export interface PreviewQuestion {
  id?: number;
  order: number;
  title: string;
  statement: string;
  marks: number;
  negative_marks?: number;
  difficulty?: QuestionDifficulty | string;
  explanation?: string;
  question_type?: QuestionType | string;
  type_config?: UniversalTypeConfig | any;
  input_format?: string;
  output_format?: string;
  constraints?: string;
  notes?: string;
  sample_input?: string;
  sample_output?: string;
  sample_explanation?: string;
  time_limit_ms?: number;
  memory_limit_mb?: number;
  allowed_languages?: string[];
  test_cases?: Array<{
    id?: number;
    input_data: string;
    expected_output: string;
    is_hidden: boolean;
    explanation?: string;
  }>;
}

interface UniversalQuestionPreviewProps {
  question: PreviewQuestion;
  mode?: "faculty" | "student";
  onClose?: () => void;
}

export default function UniversalQuestionPreview({
  question,
  mode = "faculty",
  onClose,
}: UniversalQuestionPreviewProps) {
  const qType = (question.question_type as QuestionType) || "coding";
  const config = question.type_config || {};

  // Interactive mock state for previewing student interaction
  const [selectedOption, setSelectedOption] = useState<string>("");
  const [selectedMulti, setSelectedMulti] = useState<string[]>([]);
  const [selectedBool, setSelectedBool] = useState<boolean | null>(null);
  const [blankAnswers, setBlankAnswers] = useState<Record<number, string>>({});
  const [textAnswer, setTextAnswer] = useState<string>("");
  const [numericAnswer, setNumericAnswer] = useState<string>("");

  const isFaculty = mode === "faculty";

  return (
    <div className="bg-[#0b1329] border border-[#1e2d47] rounded-2xl p-6 text-xs text-slate-200 space-y-5">
      {/* Header Info */}
      <div className="flex items-center justify-between gap-4 pb-3 border-b border-[#1e2d47]">
        <div className="flex items-center gap-3">
          <span className="w-8 h-8 rounded-xl bg-blue-500/10 border border-blue-500/20 text-blue-400 font-bold text-xs flex items-center justify-center">
            Q{question.order}
          </span>
          <div>
            <h3 className="text-sm font-bold text-slate-100">{question.title}</h3>
            <div className="flex items-center gap-2 text-[11px] text-slate-400 mt-0.5">
              <span className="font-semibold text-emerald-400">{question.marks} Marks</span>
              {Number(question.negative_marks) > 0 && (
                <>
                  <span>•</span>
                  <span className="text-rose-400">-{question.negative_marks} Neg Marks</span>
                </>
              )}
              {question.difficulty && (
                <>
                  <span>•</span>
                  <span className="capitalize text-slate-300 font-medium">
                    {question.difficulty}
                  </span>
                </>
              )}
              <span>•</span>
              <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-blue-500/10 text-blue-400 border border-blue-500/20 uppercase">
                {qType.replace("_", " ")}
              </span>
            </div>
          </div>
        </div>

        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="px-3 py-1.5 rounded-lg bg-white/5 hover:bg-white/10 text-slate-400 hover:text-slate-200 text-xs transition-colors cursor-pointer"
          >
            Close
          </button>
        )}
      </div>

      {/* Statement */}
      <div className="space-y-1.5">
        <h4 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
          Problem Statement
        </h4>
        <div className="p-4 rounded-xl bg-[#080d1a] border border-[#1e2d47] text-slate-200 whitespace-pre-wrap leading-relaxed">
          {question.statement}
        </div>
      </div>

      {/* Type Specific Preview */}
      <div className="space-y-4 pt-2">
        {/* 1. MCQ Single Choice */}
        {qType === "mcq_single" && (
          <div className="space-y-2">
            <h4 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
              {isFaculty ? "Choice Options (Faculty View)" : "Choose One Option"}
            </h4>
            <div className="space-y-2">
              {(config.options || []).map((opt: any, idx: number) => {
                const isSelected = selectedOption === opt.id;
                const isCorrect = Boolean(opt.is_correct);

                return (
                  <div
                    key={opt.id ? `prev-opt-${opt.id}-${idx}` : `prev-opt-${idx}`}
                    onClick={() => !isFaculty && setSelectedOption(opt.id)}
                    className={`p-3 rounded-xl border flex items-center justify-between gap-3 transition-colors ${
                      isFaculty && isCorrect
                        ? "bg-emerald-950/20 border-emerald-500/40 text-emerald-200"
                        : isSelected
                        ? "bg-blue-600/20 border-blue-500 text-white"
                        : "bg-[#080d1a] border-[#1e2d47] text-slate-300 hover:border-slate-600"
                    } ${!isFaculty ? "cursor-pointer" : ""}`}
                  >
                    <div className="flex items-center gap-3">
                      <div
                        className={`w-5 h-5 rounded-full border flex items-center justify-center shrink-0 ${
                          isSelected || (isFaculty && isCorrect)
                            ? isFaculty && isCorrect
                              ? "border-emerald-500 bg-emerald-500 text-white"
                              : "border-blue-500 bg-blue-500 text-white"
                            : "border-slate-600 bg-slate-800"
                        }`}
                      >
                        {(isSelected || (isFaculty && isCorrect)) && (
                          <div className="w-2 h-2 rounded-full bg-white" />
                        )}
                      </div>
                      <span className="font-mono text-slate-500">
                        {String.fromCharCode(65 + idx)}.
                      </span>
                      <span>{opt.text}</span>
                    </div>

                    {isFaculty && isCorrect && (
                      <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 shrink-0">
                        Correct Answer
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* 2. MCQ Multiple Select */}
        {qType === "mcq_multi" && (
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <h4 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
                {isFaculty ? "Multiple Select Options (Faculty View)" : "Select All Correct Options"}
              </h4>
              {config.scoring_strategy && (
                <span className="text-[10px] text-amber-400 bg-amber-500/10 px-2 py-0.5 rounded border border-amber-500/20">
                  Strategy: {config.scoring_strategy}
                </span>
              )}
            </div>

            <div className="space-y-2">
              {(config.options || []).map((opt: any, idx: number) => {
                const isSelected = selectedMulti.includes(opt.id);
                const isCorrect = Boolean(opt.is_correct);

                return (
                  <div
                    key={opt.id ? `prev-multi-${opt.id}-${idx}` : `prev-multi-${idx}`}
                    onClick={() => {
                      if (isFaculty) return;
                      setSelectedMulti(
                        isSelected
                          ? selectedMulti.filter((id) => id !== opt.id)
                          : [...selectedMulti, opt.id]
                      );
                    }}
                    className={`p-3 rounded-xl border flex items-center justify-between gap-3 transition-colors ${
                      isFaculty && isCorrect
                        ? "bg-amber-950/20 border-amber-500/40 text-amber-200"
                        : isSelected
                        ? "bg-blue-600/20 border-blue-500 text-white"
                        : "bg-[#080d1a] border-[#1e2d47] text-slate-300 hover:border-slate-600"
                    } ${!isFaculty ? "cursor-pointer" : ""}`}
                  >
                    <div className="flex items-center gap-3">
                      <div
                        className={`w-5 h-5 rounded-md border flex items-center justify-center shrink-0 ${
                          isSelected || (isFaculty && isCorrect)
                            ? isFaculty && isCorrect
                              ? "border-amber-500 bg-amber-500 text-white"
                              : "border-blue-500 bg-blue-500 text-white"
                            : "border-slate-600 bg-slate-800"
                        }`}
                      >
                        {(isSelected || (isFaculty && isCorrect)) && (
                          <CheckCircle2 className="w-3.5 h-3.5" />
                        )}
                      </div>
                      <span className="font-mono text-slate-500">
                        {String.fromCharCode(65 + idx)}.
                      </span>
                      <span>{opt.text}</span>
                    </div>

                    {isFaculty && isCorrect && (
                      <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/20 shrink-0">
                        Correct Option
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* 3. True / False */}
        {qType === "true_false" && (
          <div className="space-y-3">
            <h4 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
              {isFaculty ? "Truth Value (Faculty View)" : "Choose True or False"}
            </h4>

            <div className="grid grid-cols-2 gap-4 max-w-sm">
              <button
                type="button"
                disabled={isFaculty}
                onClick={() => setSelectedBool(true)}
                className={`p-3 rounded-xl border flex items-center justify-center gap-2 font-semibold transition-all ${
                  isFaculty && config.correct_answer === true
                    ? "bg-emerald-500/20 border-emerald-500 text-emerald-300"
                    : selectedBool === true
                    ? "bg-blue-600/20 border-blue-500 text-white"
                    : "bg-[#080d1a] border-[#1e2d47] text-slate-400 hover:border-slate-600"
                } ${!isFaculty ? "cursor-pointer" : ""}`}
              >
                <CheckCircle2 className="w-4 h-4 text-emerald-400" /> True
                {isFaculty && config.correct_answer === true && " (Correct)"}
              </button>

              <button
                type="button"
                disabled={isFaculty}
                onClick={() => setSelectedBool(false)}
                className={`p-3 rounded-xl border flex items-center justify-center gap-2 font-semibold transition-all ${
                  isFaculty && config.correct_answer === false
                    ? "bg-emerald-500/20 border-emerald-500 text-emerald-300"
                    : selectedBool === false
                    ? "bg-blue-600/20 border-blue-500 text-white"
                    : "bg-[#080d1a] border-[#1e2d47] text-slate-400 hover:border-slate-600"
                } ${!isFaculty ? "cursor-pointer" : ""}`}
              >
                <XCircle className="w-4 h-4 text-rose-400" /> False
                {isFaculty && config.correct_answer === false && " (Correct)"}
              </button>
            </div>
          </div>
        )}

        {/* 4. Fill in the Blank */}
        {qType === "fill_blank" && (
          <div className="space-y-3">
            <h4 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
              Fill in the Blank Answers
            </h4>

            <div className="space-y-3">
              {(config.blanks || []).map((blank: any, idx: number) => (
                <div
                  key={blank.id ? `prev-blank-${blank.id}-${idx}` : `prev-blank-${idx}`}
                  className="p-3 rounded-xl bg-[#080d1a] border border-[#1e2d47] space-y-2"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-emerald-400">Blank #{idx + 1}</span>
                    {isFaculty && (
                      <span className="text-[10px] text-slate-400">
                        {blank.case_sensitive ? "Case sensitive" : "Case insensitive"}
                      </span>
                    )}
                  </div>

                  {isFaculty ? (
                    <div className="text-[11px]">
                      <span className="text-slate-400">Accepted Answers: </span>
                      <span className="font-mono text-emerald-300 font-semibold">
                        {(blank.accepted_answers || []).join(", ") || "(none defined)"}
                      </span>
                    </div>
                  ) : (
                    <input
                      type="text"
                      value={blankAnswers[idx] || ""}
                      onChange={(e) =>
                        setBlankAnswers({ ...blankAnswers, [idx]: e.target.value })
                      }
                      placeholder={`Enter answer for Blank #${idx + 1}`}
                      className="w-full px-3 py-2 bg-[#0c1322] border border-[#1e2d47] rounded-lg text-slate-200 focus:outline-none"
                    />
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* 5. Short Answer */}
        {qType === "short_answer" && (
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <h4 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
                Short Answer Response
              </h4>
              {isFaculty && config.match_strategy && (
                <span className="text-[10px] text-blue-400 bg-blue-500/10 px-2 py-0.5 rounded border border-blue-500/20">
                  Strategy: {config.match_strategy}
                </span>
              )}
            </div>

            {isFaculty ? (
              <div className="p-3 rounded-xl bg-[#080d1a] border border-[#1e2d47] space-y-1.5 text-[11px]">
                {config.match_strategy === "exact_normalized" && (
                  <div>
                    <span className="text-slate-400">Accepted Answers: </span>
                    <span className="font-mono text-blue-300 font-semibold">
                      {(config.accepted_answers || []).join(", ")}
                    </span>
                  </div>
                )}
                {config.match_strategy === "regex" && (
                  <div>
                    <span className="text-slate-400">Regex Pattern: </span>
                    <span className="font-mono text-blue-300 font-semibold">
                      {config.regex_pattern}
                    </span>
                  </div>
                )}
                {config.match_strategy === "contains_keywords" && (
                  <div>
                    <span className="text-slate-400">Keywords: </span>
                    <span className="font-mono text-blue-300 font-semibold">
                      {(config.keywords || []).join(", ")}
                    </span>
                  </div>
                )}
              </div>
            ) : (
              <input
                type="text"
                value={textAnswer}
                onChange={(e) => setTextAnswer(e.target.value)}
                placeholder="Type your concise answer..."
                className="w-full px-3 py-2 bg-[#080d1a] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none text-xs"
              />
            )}
          </div>
        )}

        {/* 6. Long Answer */}
        {qType === "long_answer" && (
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <h4 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
                Descriptive Answer
              </h4>
              <span className="text-[10px] text-indigo-400 bg-indigo-500/10 px-2 py-0.5 rounded border border-indigo-500/20">
                Word Target: {config.min_words || 50} – {config.max_words || 500} words
              </span>
            </div>

            <div className="p-3 rounded-xl bg-indigo-500/10 border border-indigo-500/30 flex items-center gap-2 text-indigo-300 text-[11px]">
              <AlertTriangle className="w-4 h-4 shrink-0 text-indigo-400" />
              <span>This question requires manual evaluation by faculty.</span>
            </div>

            {isFaculty && config.rubric_guide && (
              <div className="p-3 rounded-xl bg-[#080d1a] border border-[#1e2d47] space-y-1">
                <span className="text-slate-400 font-semibold text-[10px] uppercase">
                  Faculty Rubric / Guide:
                </span>
                <p className="text-slate-300 whitespace-pre-wrap">{config.rubric_guide}</p>
              </div>
            )}

            {!isFaculty && (
              <textarea
                rows={5}
                value={textAnswer}
                onChange={(e) => setTextAnswer(e.target.value)}
                placeholder="Write your comprehensive solution here..."
                className="w-full p-3 bg-[#080d1a] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none text-xs leading-relaxed"
              />
            )}
          </div>
        )}

        {/* 7. Numerical */}
        {qType === "numerical" && (
          <div className="space-y-2">
            <h4 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
              Numerical Result
            </h4>

            {isFaculty ? (
              <div className="p-3 rounded-xl bg-[#080d1a] border border-[#1e2d47] text-[11px] space-y-1">
                <div>
                  <span className="text-slate-400">Target Value: </span>
                  <span className="font-mono text-orange-400 font-bold">
                    {config.correct_value}
                  </span>
                  {config.unit && (
                    <span className="ml-1 text-slate-300 font-semibold">({config.unit})</span>
                  )}
                </div>
                <div>
                  <span className="text-slate-400">Acceptable Tolerance: </span>
                  <span className="font-mono text-slate-200 font-semibold">
                    ± {config.tolerance} {config.tolerance_type === "percentage" ? "%" : ""}
                  </span>
                </div>
              </div>
            ) : (
              <div className="flex items-center gap-2 max-w-xs">
                <input
                  type="number"
                  step="any"
                  value={numericAnswer}
                  onChange={(e) => setNumericAnswer(e.target.value)}
                  placeholder="Enter numeric result"
                  className="flex-1 px-3 py-2 bg-[#080d1a] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none font-mono"
                />
                {config.unit && (
                  <span className="px-3 py-2 rounded-xl bg-[#080d1a] border border-[#1e2d47] text-slate-400 font-mono text-xs">
                    {config.unit}
                  </span>
                )}
              </div>
            )}
          </div>
        )}

        {/* 8. Coding */}
        {qType === "coding" && (
          <div className="space-y-3">
            {/* Formats & Constraints */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {question.input_format && (
                <div>
                  <h5 className="text-[10px] font-semibold text-slate-400 uppercase mb-1">
                    Input Format
                  </h5>
                  <div className="p-2.5 rounded-xl bg-[#080d1a] border border-[#1e2d47] text-slate-300 font-mono text-[11px] whitespace-pre-wrap">
                    {question.input_format}
                  </div>
                </div>
              )}
              {question.output_format && (
                <div>
                  <h5 className="text-[10px] font-semibold text-slate-400 uppercase mb-1">
                    Output Format
                  </h5>
                  <div className="p-2.5 rounded-xl bg-[#080d1a] border border-[#1e2d47] text-slate-300 font-mono text-[11px] whitespace-pre-wrap">
                    {question.output_format}
                  </div>
                </div>
              )}
            </div>

            {question.constraints && (
              <div>
                <h5 className="text-[10px] font-semibold text-slate-400 uppercase mb-1">
                  Constraints
                </h5>
                <div className="p-2.5 rounded-xl bg-[#080d1a] border border-[#1e2d47] text-amber-300 font-mono text-[11px]">
                  {question.constraints}
                </div>
              </div>
            )}

            {(question.sample_input || question.sample_output) && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
                <div>
                  <h5 className="text-[10px] font-semibold text-slate-400 uppercase mb-1">
                    Sample Input
                  </h5>
                  <pre className="p-2.5 rounded-xl bg-[#080d1a] border border-[#1e2d47] text-slate-200 font-mono text-[11px]">
                    {question.sample_input || "(empty)"}
                  </pre>
                </div>
                <div>
                  <h5 className="text-[10px] font-semibold text-slate-400 uppercase mb-1">
                    Sample Output
                  </h5>
                  <pre className="p-2.5 rounded-xl bg-[#080d1a] border border-[#1e2d47] text-emerald-400 font-mono text-[11px]">
                    {question.sample_output || "(empty)"}
                  </pre>
                </div>
              </div>
            )}

            {isFaculty && (question.test_cases || []).length > 0 && (
              <div className="pt-2 border-t border-[#1e2d47]">
                <h5 className="text-[10px] font-semibold text-slate-400 uppercase mb-2">
                  Test Cases ({(question.test_cases || []).length})
                </h5>
                <div className="space-y-1.5">
                  {(question.test_cases || []).map((tc, idx) => (
                    <div
                      key={tc.id ? `prev-tc-${tc.id}-${idx}` : `prev-tc-${idx}`}
                      className="p-2 rounded-lg bg-[#080d1a] border border-[#1e2d47] flex items-center justify-between text-[11px]"
                    >
                      <span className="font-mono text-slate-500">#{idx + 1}</span>
                      {tc.is_hidden ? (
                        <span className="text-purple-400 flex items-center gap-1">
                          <EyeOff className="w-3 h-3" /> Hidden Test
                        </span>
                      ) : (
                        <span className="text-emerald-400 flex items-center gap-1">
                          <Eye className="w-3 h-3" /> Public Sample
                        </span>
                      )}
                      <span className="font-mono text-slate-400 truncate max-w-xs">
                        in: {tc.input_data.replace(/\n/g, " ")}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {/* 9. Django / SQL — same details as coding, plus starter files for Django */}
        {(qType === "django" || qType === "sql") && (
          <div className="space-y-3">
            {/* Formats & Constraints */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {question.input_format && (
                <div>
                  <h5 className="text-[10px] font-semibold text-slate-400 uppercase mb-1">
                    Input Format
                  </h5>
                  <div className="p-2.5 rounded-xl bg-[#080d1a] border border-[#1e2d47] text-slate-300 font-mono text-[11px] whitespace-pre-wrap">
                    {question.input_format}
                  </div>
                </div>
              )}
              {question.output_format && (
                <div>
                  <h5 className="text-[10px] font-semibold text-slate-400 uppercase mb-1">
                    Output Format
                  </h5>
                  <div className="p-2.5 rounded-xl bg-[#080d1a] border border-[#1e2d47] text-slate-300 font-mono text-[11px] whitespace-pre-wrap">
                    {question.output_format}
                  </div>
                </div>
              )}
            </div>

            {question.constraints && (
              <div>
                <h5 className="text-[10px] font-semibold text-slate-400 uppercase mb-1">
                  Constraints
                </h5>
                <div className="p-2.5 rounded-xl bg-[#080d1a] border border-[#1e2d47] text-amber-300 font-mono text-[11px]">
                  {question.constraints}
                </div>
              </div>
            )}

            {question.notes && (
              <div>
                <h5 className="text-[10px] font-semibold text-slate-400 uppercase mb-1">
                  Notes
                </h5>
                <div className="p-2.5 rounded-xl bg-[#080d1a] border border-[#1e2d47] text-slate-300 text-[11px] whitespace-pre-wrap">
                  {question.notes}
                </div>
              </div>
            )}

            {(question.sample_input || question.sample_output) && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
                <div>
                  <h5 className="text-[10px] font-semibold text-slate-400 uppercase mb-1">
                    Sample Input
                  </h5>
                  <pre className="p-2.5 rounded-xl bg-[#080d1a] border border-[#1e2d47] text-slate-200 font-mono text-[11px]">
                    {question.sample_input || "(empty)"}
                  </pre>
                </div>
                <div>
                  <h5 className="text-[10px] font-semibold text-slate-400 uppercase mb-1">
                    Sample Output
                  </h5>
                  <pre className="p-2.5 rounded-xl bg-[#080d1a] border border-[#1e2d47] text-emerald-400 font-mono text-[11px]">
                    {question.sample_output || "(empty)"}
                  </pre>
                </div>
              </div>
            )}

            {question.sample_explanation && (
              <div>
                <h5 className="text-[10px] font-semibold text-slate-400 uppercase mb-1">
                  Sample Explanation
                </h5>
                <div className="p-2.5 rounded-xl bg-[#080d1a] border border-[#1e2d47] text-slate-300 text-[11px] whitespace-pre-wrap">
                  {question.sample_explanation}
                </div>
              </div>
            )}

            {/* Django-specific: starter files */}
            {qType === "django" && config.starter_files && config.starter_files.length > 0 && (
              <div className="pt-2 border-t border-[#1e2d47]">
                <h5 className="text-[10px] font-semibold text-slate-400 uppercase mb-2">
                  Scaffold / Starter Files ({config.starter_files.length})
                </h5>
                <div className="space-y-1.5">
                  {config.starter_files.map((sf: any, idx: number) => (
                    <div
                      key={sf.path || idx}
                      className="p-2 rounded-lg bg-[#080d1a] border border-[#1e2d47] flex items-center justify-between text-[11px]"
                    >
                      <span className="font-mono text-slate-300 truncate">{sf.path}</span>
                      <div className="flex items-center gap-2 shrink-0">
                        {sf.is_protected ? (
                          <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/20">
                            Read-Only
                          </span>
                        ) : (
                          <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                            Editable
                          </span>
                        )}
                        {sf.content && (
                          <span className="text-[10px] text-slate-600 font-mono">
                            {sf.content.length} chars
                          </span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Execution limits */}
            {(question.time_limit_ms || question.memory_limit_mb) && (
              <div className="flex items-center gap-4 text-[11px] text-slate-500">
                {question.time_limit_ms && (
                  <span>Time Limit: <span className="text-slate-300 font-semibold">{question.time_limit_ms}ms</span></span>
                )}
                {question.memory_limit_mb && (
                  <span>Memory Limit: <span className="text-slate-300 font-semibold">{question.memory_limit_mb}MB</span></span>
                )}
              </div>
            )}

            {isFaculty && (question.test_cases || []).length > 0 && (
              <div className="pt-2 border-t border-[#1e2d47]">
                <h5 className="text-[10px] font-semibold text-slate-400 uppercase mb-2">
                  Test Cases ({(question.test_cases || []).length})
                </h5>
                <div className="space-y-1.5">
                  {(question.test_cases || []).map((tc, idx) => (
                    <div
                      key={tc.id ? `prev-tc-${tc.id}-${idx}` : `prev-tc-${idx}`}
                      className="p-2 rounded-lg bg-[#080d1a] border border-[#1e2d47] flex items-center justify-between text-[11px]"
                    >
                      <span className="font-mono text-slate-500">#{idx + 1}</span>
                      {tc.is_hidden ? (
                        <span className="text-purple-400 flex items-center gap-1">
                          <EyeOff className="w-3 h-3" /> Hidden Test
                        </span>
                      ) : (
                        <span className="text-emerald-400 flex items-center gap-1">
                          <Eye className="w-3 h-3" /> Public Sample
                        </span>
                      )}
                      <span className="font-mono text-slate-400 truncate max-w-xs">
                        {qType === "sql" ? (() => {
                          try {
                            const parsed = JSON.parse(tc.input_data || "{}");
                            const schemaLen = (parsed.schema_sql || "").length;
                            const seedLen = (parsed.seed_sql || "").length;
                            return `schema: ${schemaLen} chars | seed: ${seedLen} chars`;
                          } catch { return "SQL fixture"; }
                        })() : qType === "django" ? (
                          `Test Suite: ${tc.input_data.length} chars`
                        ) : (
                          `in: ${tc.input_data.replace(/\n/g, " ")}`
                        )}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
