"use client";

import React, { useEffect, useState, useRef } from "react";
import {
  Check,
  X,
  Clock,
  AlertTriangle,
  AlertCircle,
  Loader2,
  Circle,
  Terminal,
} from "lucide-react";

export interface TestResultItem {
  id?: number | null;
  test_case_order?: number;
  order?: number;
  verdict: string;
  status?: string;
  time_ms?: number | null;
  memory_mb?: number | null;
  output_matched?: boolean | null;
}

export interface SubmissionData {
  id?: number;
  verdict: string;
  score?: string | number | null;
  passed_test_cases?: number | null;
  total_test_cases?: number | null;
  compiler_output?: string | null;
  judged_at?: string | null;
  test_results?: TestResultItem[];
}

export interface SubmissionResultPanelProps {
  status: "idle" | "pending" | "running" | "completed" | "error";
  result: SubmissionData | null;
  marks?: number;
  totalTestCasesHint?: number;
  errorMessage?: string | null;
}

type DisplayState = "waiting" | "testing" | "passed" | "failed" | "error";

interface ResolvedTestCase {
  key: string;
  index: number;
  state: DisplayState;
  verdictText: string;
  verdictRaw: string;
  timeMs?: number | null;
}

/**
 * Maps raw backend verdict code to readable label, display state, and style.
 */
function parseVerdict(verdictRaw: string): {
  state: DisplayState;
  label: string;
  badgeLabel: string;
  colorClass: string;
  badgeClass: string;
} {
  const norm = (verdictRaw || "").toLowerCase().trim();

  switch (norm) {
    case "accepted":
      return {
        state: "passed",
        label: "Passed",
        badgeLabel: "Accepted",
        colorClass: "text-emerald-400",
        badgeClass: "bg-emerald-500/10 text-emerald-400 border-emerald-500/30",
      };
    case "wrong_answer":
      return {
        state: "failed",
        label: "Failed",
        badgeLabel: "Wrong Answer",
        colorClass: "text-rose-400",
        badgeClass: "bg-rose-500/10 text-rose-400 border-rose-500/30",
      };
    case "tle":
    case "time_limit_exceeded":
      return {
        state: "failed",
        label: "Time Limit Exceeded",
        badgeLabel: "Time Limit Exceeded",
        colorClass: "text-amber-400",
        badgeClass: "bg-amber-500/10 text-amber-400 border-amber-500/30",
      };
    case "mle":
    case "memory_limit_exceeded":
      return {
        state: "failed",
        label: "Memory Limit Exceeded",
        badgeLabel: "Memory Limit Exceeded",
        colorClass: "text-orange-400",
        badgeClass: "bg-orange-500/10 text-orange-400 border-orange-500/30",
      };
    case "runtime_error":
      return {
        state: "failed",
        label: "Runtime Error",
        badgeLabel: "Runtime Error",
        colorClass: "text-rose-400",
        badgeClass: "bg-rose-500/10 text-rose-400 border-rose-500/30",
      };
    case "ole":
    case "output_limit_exceeded":
      return {
        state: "failed",
        label: "Output Limit Exceeded",
        badgeLabel: "Output Limit Exceeded",
        colorClass: "text-amber-400",
        badgeClass: "bg-amber-500/10 text-amber-400 border-amber-500/30",
      };
    case "compilation_error":
      return {
        state: "error",
        label: "Compilation Error",
        badgeLabel: "Compilation Error",
        colorClass: "text-purple-400",
        badgeClass: "bg-purple-500/10 text-purple-400 border-purple-500/30",
      };
    case "internal_error":
      return {
        state: "error",
        label: "Judge Internal Error",
        badgeLabel: "Internal Error",
        colorClass: "text-slate-400",
        badgeClass: "bg-slate-500/10 text-slate-400 border-slate-500/30",
      };
    case "running":
      return {
        state: "testing",
        label: "Testing...",
        badgeLabel: "Running...",
        colorClass: "text-blue-400",
        badgeClass: "bg-blue-500/10 text-blue-400 border-blue-500/30",
      };
    case "pending":
    default:
      return {
        state: "waiting",
        label: "Waiting",
        badgeLabel: "Pending",
        colorClass: "text-slate-400",
        badgeClass: "bg-slate-500/10 text-slate-400 border-slate-500/30",
      };
  }
}

export default function SubmissionResultPanel({
  status,
  result,
  marks,
  totalTestCasesHint = 0,
  errorMessage,
}: SubmissionResultPanelProps) {
  // Check reduced motion
  const [prefersReducedMotion, setPrefersReducedMotion] = useState(false);
  useEffect(() => {
    if (typeof window !== "undefined" && window.matchMedia) {
      const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
      setPrefersReducedMotion(mq.matches);
      const listener = (e: MediaQueryListEvent) => setPrefersReducedMotion(e.matches);
      mq.addEventListener?.("change", listener);
      return () => mq.removeEventListener?.("change", listener);
    }
  }, []);

  // Track animated revealed count for progressive display
  const [revealedCount, setRevealedCount] = useState<number>(0);
  const [displayedPassedCount, setDisplayedPassedCount] = useState<number>(0);
  const animationTimerRef = useRef<NodeJS.Timeout[]>([]);

  // Cleanup timers on unmount
  useEffect(() => {
    return () => {
      animationTimerRef.current.forEach((t) => clearTimeout(t));
      animationTimerRef.current = [];
    };
  }, []);

  // Determine actual test count & results
  const testResults = result?.test_results || [];
  const actualTotal =
    result?.total_test_cases ?? (testResults.length > 0 ? testResults.length : totalTestCasesHint);
  const actualPassed = result?.passed_test_cases ?? 0;

  // Whenever a new completed result with test_results arrives, handle reveal animation
  useEffect(() => {
    // Clear any pending timers
    animationTimerRef.current.forEach((t) => clearTimeout(t));
    animationTimerRef.current = [];

    if (status !== "completed" || testResults.length === 0) {
      setRevealedCount(0);
      setDisplayedPassedCount(0);
      return;
    }

    if (prefersReducedMotion) {
      // Immediate final display without animation
      setRevealedCount(testResults.length);
      setDisplayedPassedCount(actualPassed);
      return;
    }

    // Smooth reveal: step through each test case result rapidly (80ms per case)
    const stepMs = 80;
    let runningPassed = 0;

    testResults.forEach((tc, idx) => {
      const timer = setTimeout(() => {
        setRevealedCount(idx + 1);
        if (tc.verdict === "accepted") {
          runningPassed++;
          setDisplayedPassedCount(runningPassed);
        }
      }, (idx + 1) * stepMs);
      animationTimerRef.current.push(timer);
    });

    // Final safety sync
    const finalTimer = setTimeout(() => {
      setRevealedCount(testResults.length);
      setDisplayedPassedCount(actualPassed);
    }, (testResults.length + 1) * stepMs);
    animationTimerRef.current.push(finalTimer);
  }, [status, result?.id, testResults, actualPassed, prefersReducedMotion]);

  // If idle
  if (status === "idle" && !result) {
    return (
      <div className="flex flex-col items-center justify-center p-8 text-center text-slate-500 space-y-2">
        <Circle className="w-8 h-8 text-slate-600 stroke-[1.5]" />
        <p className="text-xs">Click Submit to grade your solution against test cases.</p>
      </div>
    );
  }

  // If error occurred (network error, timeout, etc.)
  if (status === "error" || errorMessage) {
    return (
      <div
        className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 space-y-2"
        role="alert"
      >
        <div className="flex items-center gap-2 font-semibold text-sm text-rose-200">
          <AlertCircle className="w-4 h-4 text-rose-400" />
          Submission Status Error
        </div>
        <p className="text-xs text-rose-300/90 leading-relaxed">
          {errorMessage || "Unable to determine submission status. Please check your connection and try again."}
        </p>
      </div>
    );
  }

  // If Compilation Error
  const isCompilationError =
    result?.verdict === "compilation_error" ||
    (status === "completed" && result?.compiler_output && testResults.length === 0);

  if (isCompilationError) {
    return (
      <div className="space-y-4" role="status" aria-live="polite">
        <div className="flex items-center justify-between p-3 rounded-xl bg-purple-500/10 border border-purple-500/30">
          <div className="flex items-center gap-2.5">
            <AlertTriangle className="w-5 h-5 text-purple-400" />
            <div>
              <div className="text-sm font-bold text-purple-200">Compilation Error</div>
              <div className="text-xs text-purple-300/80">
                Your code failed to compile. Review compiler diagnostics below.
              </div>
            </div>
          </div>
          <span className="text-xs font-semibold px-2.5 py-1 rounded-full bg-purple-500/20 text-purple-300 border border-purple-500/40">
            0 / {actualTotal || marks || 1}
          </span>
        </div>

        {result?.compiler_output && (
          <div className="space-y-1.5">
            <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
              <Terminal className="w-3.5 h-3.5 text-yellow-400" />
              Compiler Output
            </div>
            <pre className="p-3 rounded-lg bg-[#080d1a] border border-[#1e2d47] text-xs font-mono text-yellow-300 whitespace-pre-wrap overflow-x-auto max-h-56 leading-relaxed">
              {result.compiler_output}
            </pre>
          </div>
        )}
      </div>
    );
  }

  // Build test case rows based on state
  let testCaseRows: ResolvedTestCase[] = [];

  const isSSR = typeof window === "undefined";

  if (status === "pending") {
    // Waiting state: if count is known, show rows waiting; else minimal queue banner
    const count = actualTotal > 0 ? actualTotal : (testResults.length > 0 ? testResults.length : 0);
    testCaseRows = Array.from({ length: count }, (_, i) => ({
      key: `waiting-${i}`,
      index: i + 1,
      state: "waiting",
      verdictText: "Waiting",
      verdictRaw: "pending",
    }));
  } else if (status === "running") {
    // Live intermediate testing state
    if (testResults.length > 0) {
      testCaseRows = testResults.map((tc, idx) => {
        const isFinished =
          tc.verdict !== "running" &&
          tc.verdict !== "pending" &&
          tc.status !== "running" &&
          tc.status !== "pending";

        if (isFinished) {
          const parsed = parseVerdict(tc.verdict);
          return {
            key: `tc-${tc.id || tc.test_case_order || idx}`,
            index: tc.test_case_order || idx + 1,
            state: parsed.state,
            verdictText: parsed.label,
            verdictRaw: tc.verdict,
            timeMs: tc.time_ms ?? null,
          };
        }

        const isWaiting = tc.verdict === "pending" || tc.status === "pending";
        return {
          key: `tc-${tc.id || tc.test_case_order || idx}`,
          index: tc.test_case_order || idx + 1,
          state: (isWaiting ? "waiting" : "testing") as DisplayState,
          verdictText: isWaiting ? "Waiting" : "Testing...",
          verdictRaw: isWaiting ? "pending" : "running",
          timeMs: null,
        };
      });
    } else {
      const count = actualTotal > 0 ? actualTotal : 0;
      testCaseRows = Array.from({ length: count }, (_, i) => ({
        key: `testing-${i}`,
        index: i + 1,
        state: "testing",
        verdictText: "Testing...",
        verdictRaw: "running",
      }));
    }
  } else if (status === "completed") {
    // Terminal state: map each final result
    testCaseRows = testResults.map((tc, idx) => {
      const parsed = parseVerdict(tc.verdict);
      return {
        key: `tc-${tc.id || tc.test_case_order || idx}`,
        index: tc.test_case_order || idx + 1,
        state: parsed.state,
        verdictText: parsed.label,
        verdictRaw: tc.verdict,
        timeMs: tc.time_ms ?? null,
      };
    });
  }

  // Passed ratio for aggregate count
  const effectiveTotal = actualTotal || testCaseRows.length || 0;
  const effectivePassed =
    status === "completed" || status === "running"
      ? actualPassed
      : 0;

  const percent =
    effectiveTotal > 0 ? Math.round((effectivePassed / effectiveTotal) * 100) : 0;

  // Header verdict styling
  const overallVerdict = result?.verdict || (status === "running" ? "running" : "pending");
  const overallParsed = parseVerdict(overallVerdict);

  return (
    <div className="space-y-4" role="status" aria-live="polite">
      {/* ── Summary Header ── */}
      <div className="p-4 rounded-xl bg-[#0c1322] border border-slate-800/90 shadow-sm space-y-3">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div>
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400 block mb-0.5">
              Submission Result
            </span>
            <div className="flex items-center gap-2">
              <span className="text-base font-bold text-slate-100">
                {status === "completed"
                  ? `${effectivePassed} / ${effectiveTotal} Test Cases Passed`
                  : status === "running"
                  ? (effectivePassed > 0
                      ? `${effectivePassed} / ${effectiveTotal} Test Cases Passed`
                      : "Evaluating Test Cases...")
                  : "Submission Queued..."}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {result?.score !== undefined && result?.score !== null && marks !== undefined && (
              <span className="text-xs font-semibold px-2.5 py-1 rounded-md bg-slate-800 text-slate-200 border border-slate-700">
                {result.score} / {marks} pts
              </span>
            )}
            <span
              className={`text-xs px-2.5 py-1 rounded-full font-medium border ${overallParsed.badgeClass}`}
            >
              {overallParsed.badgeLabel}
            </span>
          </div>
        </div>

        {/* Progress bar */}
        {effectiveTotal > 0 && (
          <div className="w-full bg-slate-800/80 rounded-full h-1.5 overflow-hidden">
            <div
              className={`h-full transition-all duration-300 ease-out ${
                effectivePassed === effectiveTotal
                  ? "bg-emerald-400"
                  : effectivePassed > 0
                  ? "bg-blue-400"
                  : "bg-slate-700"
              }`}
              style={{ width: `${percent}%` }}
              aria-valuenow={effectivePassed}
              aria-valuemin={0}
              aria-valuemax={effectiveTotal}
            />
          </div>
        )}
      </div>

      {/* ── Individual Test Cases List ── */}
      {testCaseRows.length > 0 ? (
        <div className="space-y-2">
          {testCaseRows.map((tc) => {
            const isPassed = tc.state === "passed";
            const isFailed = tc.state === "failed";
            const isTesting = tc.state === "testing";
            const isWaiting = tc.state === "waiting";

            return (
              <div
                key={tc.key}
                className={`flex items-center justify-between px-3.5 py-2.5 rounded-lg border transition-all duration-200 ${
                  isPassed
                    ? "bg-emerald-500/[0.04] border-emerald-500/20"
                    : isFailed
                    ? "bg-rose-500/[0.04] border-rose-500/20"
                    : isTesting
                    ? "bg-blue-500/[0.04] border-blue-500/20"
                    : "bg-slate-900/60 border-slate-800/80"
                }`}
                aria-label={`Test Case ${tc.index}: ${tc.verdictText}`}
              >
                <div className="flex items-center gap-3">
                  {/* Status Icon */}
                  <span className="flex items-center justify-center w-5 h-5" aria-hidden="true">
                    {isWaiting && (
                      <Circle className="w-3.5 h-3.5 text-slate-500 stroke-[2]" />
                    )}
                    {isTesting && (
                      <Loader2 className="w-4 h-4 animate-spin text-blue-400" />
                    )}
                    {isPassed && (
                      <span className="tc-animate-pop inline-flex items-center justify-center w-4 h-4 rounded-full bg-emerald-500/20 text-emerald-400 border border-emerald-500/40">
                        <Check className="w-3 h-3 stroke-[2.5]" />
                      </span>
                    )}
                    {isFailed && (
                      <span className="tc-animate-shake inline-flex items-center justify-center w-4 h-4 rounded-full bg-rose-500/20 text-rose-400 border border-rose-500/40">
                        {tc.verdictRaw === "tle" || tc.verdictRaw === "time_limit_exceeded" ? (
                          <Clock className="w-2.5 h-2.5 stroke-[2.5]" />
                        ) : tc.verdictRaw === "mle" || tc.verdictRaw === "memory_limit_exceeded" ? (
                          <AlertTriangle className="w-2.5 h-2.5 stroke-[2.5]" />
                        ) : (
                          <X className="w-3 h-3 stroke-[2.5]" />
                        )}
                      </span>
                    )}
                  </span>

                  {/* Test Case Label & Verdict Text */}
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-slate-200">
                      Test Case {tc.index}
                    </span>
                    <span className="text-xs text-slate-600">—</span>
                    <span
                      className={`text-xs font-medium ${
                        isPassed
                          ? "text-emerald-400 font-semibold"
                          : isFailed
                          ? tc.verdictRaw === "tle" || tc.verdictRaw === "time_limit_exceeded"
                            ? "text-amber-400 font-semibold"
                            : "text-rose-400 font-semibold"
                          : isTesting
                          ? "text-blue-400"
                          : "text-slate-400"
                      }`}
                    >
                      {tc.verdictText}
                    </span>
                  </div>
                </div>

                {/* Right: Runtime in ms if available */}
                {tc.timeMs !== undefined && tc.timeMs !== null && (
                  <span className="text-[11px] font-mono text-slate-500">
                    {tc.timeMs}ms
                  </span>
                )}
              </div>
            );
          })}
        </div>
      ) : status === "pending" || status === "running" ? (
        <div className="p-4 rounded-lg bg-slate-900/60 border border-slate-800 flex items-center gap-3 text-xs text-slate-400">
          <Loader2 className="w-4 h-4 animate-spin text-blue-400" />
          <span>
            {status === "pending"
              ? "Submission queued. Preparing judge environment..."
              : "Executing submission against test suite..."}
          </span>
        </div>
      ) : null}

      {/* Compiler Output if available for non-fatal warnings */}
      {result?.compiler_output && !isCompilationError && (
        <div className="space-y-1.5 pt-1">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
            <Terminal className="w-3.5 h-3.5 text-yellow-400" />
            Compiler Diagnostics
          </div>
          <pre className="p-3 rounded-lg bg-[#080d1a] border border-[#1e2d47] text-xs font-mono text-yellow-300 whitespace-pre-wrap overflow-x-auto max-h-36 leading-relaxed">
            {result.compiler_output}
          </pre>
        </div>
      )}
    </div>
  );
}
