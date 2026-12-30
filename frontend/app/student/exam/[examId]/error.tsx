"use client";

import { useEffect } from "react";

export default function ExamErrorBoundary({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("🚨 CRITICAL EXAM ERROR CAUGHT:", error);
  }, [error]);

  return (
    <div className="min-h-screen bg-[#0a0e1a] text-slate-100 flex flex-col items-center justify-center p-6">
      <div className="max-w-2xl w-full bg-[#0f172a] border border-rose-500/40 rounded-2xl p-6 shadow-2xl space-y-4">
        <h2 className="text-xl font-bold text-rose-400">Exam Workspace Encountered An Error</h2>
        <div className="bg-black/50 p-4 rounded-xl border border-border/50 text-xs font-mono text-rose-300 whitespace-pre-wrap overflow-auto max-h-60">
          {error?.message || "Unknown error"}
        </div>
        {error?.stack && (
          <details className="text-xs text-slate-400">
            <summary className="cursor-pointer mb-2 font-mono text-slate-300">View Stack Trace</summary>
            <pre className="p-3 bg-black/60 rounded-lg overflow-auto max-h-80 whitespace-pre-wrap text-[11px] font-mono text-slate-400">
              {error.stack}
            </pre>
          </details>
        )}
        <div className="flex items-center gap-3 pt-2">
          <button
            onClick={() => reset()}
            className="px-4 py-2 bg-rose-600 hover:bg-rose-500 text-white rounded-xl text-xs font-bold transition-all cursor-pointer"
          >
            Retry Loading
          </button>
          <button
            onClick={() => window.location.href = "/student/exams"}
            className="px-4 py-2 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded-xl text-xs font-semibold transition-all cursor-pointer"
          >
            Back to Exams
          </button>
        </div>
      </div>
    </div>
  );
}
