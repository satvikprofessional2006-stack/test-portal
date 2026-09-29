"use client";

import { useEffect, useRef, useState, useCallback } from "react";
import { useParams, useRouter } from "next/navigation";
import dynamic from "next/dynamic";
import { useAuthStore } from "@/lib/store";
import { sessionsApi, submissionsApi, examsApi, securityApi } from "@/lib/api";
import toast from "react-hot-toast";
import {
  Play, Send, Save, ChevronLeft, ChevronRight,
  Clock, Code2, CheckCircle, XCircle, AlertCircle,
  Terminal, BookOpen, Loader2, LogOut, ShieldAlert,
  Maximize, AlertTriangle, Lock, Shield
} from "lucide-react";

// Monaco loaded dynamically (SSR-safe)
const MonacoEditor = dynamic(() => import("@monaco-editor/react"), { ssr: false });

// ─── Types ────────────────────────────────────────────────────────────────────
interface Question {
  id: number;
  order: number;
  title: string;
  statement: string;
  input_format: string;
  output_format: string;
  constraints: string;
  notes: string;
  sample_input: string;
  sample_output: string;
  sample_explanation: string;
  time_limit_ms: number;
  memory_limit_mb: number;
  marks: number;
  allowed_languages: string[] | null;
  sample_test_cases: { id: number; input_data: string; expected_output: string }[];
}

interface Exam {
  id: number;
  title: string;
  instructions: string;
  duration_seconds: number;
  allowed_languages: string[];
  max_violations?: number;
  questions: Question[];
}

interface Session {
  id: number;
  seconds_remaining: number;
  status: string;
  expires_at: string;
  violation_count?: number;
  max_violations?: number;
  is_flagged?: boolean;
  flag_reason?: string;
}

const LANG_MAP: Record<string, string> = {
  python: "python",
  python3: "python",
  javascript: "javascript",
  js: "javascript",
  cpp: "cpp",
  cpp17: "cpp",
  c: "c",
  java: "java",
};

const LANG_DEFAULT: Record<string, string> = {
  python: `# Write your Python solution here
import sys

def main():
    input_data = sys.stdin.read().split()
    if not input_data:
        return
    # Read inputs and print result
    print(" ".join(input_data))

if __name__ == '__main__':
    main()
`,
  python3: `# Write your Python solution here
import sys

def main():
    input_data = sys.stdin.read().split()
    if not input_data:
        return
    print(" ".join(input_data))

if __name__ == '__main__':
    main()
`,
  javascript: `// Write your JavaScript solution here
const fs = require('fs');

function main() {
    const input = fs.readFileSync(0, 'utf-8').trim();
    console.log(input);
}

main();
`,
  cpp: `#include <iostream>
#include <vector>
#include <string>
using namespace std;

int main() {
    ios_base::sync_with_stdio(false);
    cin.tie(NULL);
    // your code here
    return 0;
}
`,
  cpp17: `#include <iostream>
#include <vector>
#include <string>
using namespace std;

int main() {
    ios_base::sync_with_stdio(false);
    cin.tie(NULL);
    // your code here
    return 0;
}
`,
  c: `#include <stdio.h>
#include <stdlib.h>

int main() {
    // your code here
    return 0;
}
`,
  java: `import java.util.Scanner;

public class Main {
    public static void main(String[] args) {
        Scanner sc = new Scanner(System.in);
        // your code here
    }
}
`,
};

function formatTime(seconds: number) {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  return h > 0
    ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`
    : `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function VerdictBadge({ verdict }: { verdict: string }) {
  const labels: Record<string, string> = {
    accepted: "Accepted", wrong_answer: "Wrong Answer",
    tle: "TLE", mle: "MLE", compilation_error: "Compilation Error",
    runtime_error: "Runtime Error", pending: "Pending", running: "Running...",
    internal_error: "Internal Error", ole: "Output Limit Exceeded",
  };
  return (
    <span className={`verdict-${verdict} text-xs px-2.5 py-1 rounded-full font-medium`}>
      {labels[verdict] || verdict}
    </span>
  );
}

export default function ExamPage() {
  const { examId } = useParams<{ examId: string }>();
  const router = useRouter();
  const { user } = useAuthStore();

  // Exam state
  const [exam, setExam] = useState<Exam | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [currentQ, setCurrentQ] = useState(0);
  const [loading, setLoading] = useState(true);

  // Editor state
  const [language, setLanguage] = useState("python3");
  const [code, setCode] = useState<Record<string, Record<string, string>>>({}); // {qId: {lang: code}}
  const [stdin, setStdin] = useState("");

  // UI panels
  const [outputTab, setOutputTab] = useState<"output" | "verdict">("output");
  const [runOutput, setRunOutput] = useState<any>(null);
  const [submitResult, setSubmitResult] = useState<any>(null);
  const [runLoading, setRunLoading] = useState(false);
  const [submitLoading, setSubmitLoading] = useState(false);

  // Security & Anti-cheating state
  const [violations, setViolations] = useState<number>(0);
  const [maxViolations, setMaxViolations] = useState<number>(5);
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);
  const [showFullscreenModal, setShowFullscreenModal] = useState<boolean>(false);
  const [showViolationModal, setShowViolationModal] = useState<boolean>(false);
  const [latestViolation, setLatestViolation] = useState<{
    type: string;
    title: string;
    message: string;
    count: number;
  } | null>(null);
  const [isTerminated, setIsTerminated] = useState<boolean>(false);
  const [terminationReason, setTerminationReason] = useState<string>("");

  // Timer
  const [secondsLeft, setSecondsLeft] = useState(0);
  const timerRef = useRef<NodeJS.Timeout | null>(null);

  // Autosave
  const [saveStatus, setSaveStatus] = useState<"saved" | "saving" | "unsaved">("saved");
  const autosaveRef = useRef<NodeJS.Timeout | null>(null);
  const heartbeatRef = useRef<NodeJS.Timeout | null>(null);

  const question = exam?.questions[currentQ];

  // ─── Initialise ─────────────────────────────────────────────────────────────
  useEffect(() => {
    if (!user || user.role !== "student") { router.replace("/login"); return; }
    initExam();
  }, [examId]);

  const initExam = async () => {
    try {
      // Enter/resume session
      const sessionRes = await sessionsApi.enter(Number(examId));
      const sessionData = sessionRes.data.data;
      setSession(sessionData);
      setSecondsLeft(sessionData.seconds_remaining);
      setViolations(sessionData.violation_count || 0);

      // Fetch exam details
      const examRes = await examsApi.examDetail(Number(examId));
      const examData = examRes.data.data;
      setExam(examData);
      const limit = examData.max_violations || sessionData.max_violations || 5;
      setMaxViolations(limit);

      if (sessionData.is_flagged || (sessionData.violation_count && sessionData.violation_count >= limit)) {
        setIsTerminated(true);
        setTerminationReason(sessionData.flag_reason || "Exam attempt has reached the maximum allowed security violations.");
      } else {
        // Check fullscreen status on startup
        if (typeof document !== "undefined" && !document.fullscreenElement) {
          setShowFullscreenModal(true);
        }
      }

      // Load saved drafts for first question
      if (examData.questions.length > 0) {
        const q0 = examData.questions[0];
        await loadDraft(q0.id, examData.allowed_languages[0]);
      }

      setLoading(false);
    } catch (err: any) {
      const msg = err?.response?.data?.errors?.detail || "Failed to enter exam.";
      toast.error(msg);
      router.push("/student/exams");
    }
  };

  const loadDraft = async (questionId: number, defaultLang: string) => {
    try {
      const res = await sessionsApi.drafts(questionId);
      const drafts: any[] = res.data.data || [];
      const primary = drafts.find(d => d.is_primary_language) || drafts[0];
      if (primary) {
        setLanguage(primary.language);
        setCode(prev => ({
          ...prev,
          [questionId]: { ...(prev[questionId] || {}), [primary.language]: primary.code },
        }));
      } else {
        const lang = defaultLang || "python";
        setLanguage(lang);
        setCode(prev => ({
          ...prev,
          [questionId]: { ...(prev[questionId] || {}), [lang]: LANG_DEFAULT[lang] || "" },
        }));
      }
    } catch {}
  };

  // ─── Timer ──────────────────────────────────────────────────────────────────
  useEffect(() => {
    if (!session) return;
    timerRef.current = setInterval(() => {
      setSecondsLeft(prev => {
        if (prev <= 1) {
          clearInterval(timerRef.current!);
          handleTimeExpired();
          return 0;
        }
        return prev - 1;
      });
    }, 1000);

    // Sync timer with server every 60s
    const syncTimer = setInterval(async () => {
      try {
        const res = await sessionsApi.timer();
        setSecondsLeft(res.data.data.seconds_remaining);
        if (res.data.data.status === "timed_out") {
          handleTimeExpired();
        }
      } catch {}
    }, 60000);

    return () => {
      clearInterval(timerRef.current!);
      clearInterval(syncTimer);
    };
  }, [session]);

  // ─── Heartbeat ──────────────────────────────────────────────────────────────
  useEffect(() => {
    if (!session) return;
    heartbeatRef.current = setInterval(async () => {
      try {
        await sessionsApi.heartbeat({ current_question_order: currentQ + 1 });
      } catch {}
    }, 30000);
    return () => clearInterval(heartbeatRef.current!);
  }, [session, currentQ]);

  // ─── Autosave ───────────────────────────────────────────────────────────────
  const triggerAutosave = useCallback(async () => {
    if (!question) return;
    const currentCode = code[question.id]?.[language] || "";
    setSaveStatus("saving");
    try {
      await sessionsApi.autosave({
        question_id: question.id,
        language,
        code: currentCode,
        is_primary_language: true,
      });
      setSaveStatus("saved");
    } catch {
      setSaveStatus("unsaved");
    }
  }, [question, language, code]);

  useEffect(() => {
    setSaveStatus("unsaved");
    if (autosaveRef.current) clearTimeout(autosaveRef.current);
    autosaveRef.current = setTimeout(triggerAutosave, 3000);
    return () => { if (autosaveRef.current) clearTimeout(autosaveRef.current); };
  }, [code, language]);

  // ─── Fullscreen & Anti-Cheat Violation Actions ─────────────────────────────
  const enterFullscreen = async () => {
    try {
      const elem = document.documentElement as any;
      if (elem.requestFullscreen) {
        await elem.requestFullscreen();
      } else if (elem.webkitRequestFullscreen) {
        await elem.webkitRequestFullscreen();
      } else if (elem.mozRequestFullScreen) {
        await elem.mozRequestFullScreen();
      } else if (elem.msRequestFullscreen) {
        await elem.msRequestFullscreen();
      }
      setIsFullscreen(true);
      setShowFullscreenModal(false);
      securityApi.logEvent("fullscreen_enter", {});
    } catch {
      toast.error("Please allow fullscreen mode to proceed with the exam.");
    }
  };

  const recordViolation = async (
    eventType: string,
    title: string,
    message: string,
    payload: Record<string, any> = {}
  ) => {
    // 1. Immediately trigger autosave before logging to preserve candidate code
    await triggerAutosave();

    try {
      const res = await securityApi.logEvent(eventType, {
        ...payload,
        timestamp: new Date().toISOString(),
      });
      const data = res.data;
      const newCount = typeof data.violation_count === "number" ? data.violation_count : (violations + 1);
      const maxLimit = typeof data.max_violations === "number" ? data.max_violations : maxViolations;

      setViolations(newCount);
      setMaxViolations(maxLimit);

      // Check if max violations reached
      if (data.max_violations_reached || newCount >= maxLimit) {
        setIsTerminated(true);
        setTerminationReason(
          data.message || `Maximum allowed security violations (${newCount}/${maxLimit}) exceeded. Your exam has been automatically submitted and flagged for administrator review.`
        );
        toast.error("🚨 Maximum violations reached! Exam auto-submitted.", { duration: 6000 });
        try {
          await sessionsApi.complete();
        } catch {}
        setTimeout(() => {
          router.replace("/student/exams");
        }, 5000);
        return;
      }

      // Show violation warning dialog to student
      setLatestViolation({
        type: eventType,
        title,
        message,
        count: newCount,
      });
      setShowViolationModal(true);
      toast.error(`⚠️ Security Warning (${newCount}/${maxLimit}): ${title}`, { duration: 4000 });
    } catch {
      setViolations(prev => prev + 1);
    }
  };

  // Fullscreen event listener
  useEffect(() => {
    const onFullscreenChange = () => {
      const isFull = !!(document.fullscreenElement || (document as any).webkitFullscreenElement);
      setIsFullscreen(isFull);
      if (!isFull && !loading && session && !isTerminated) {
        setShowFullscreenModal(true);
        recordViolation(
          "fullscreen_exit",
          "Fullscreen Exited",
          "Exiting fullscreen mode is strictly prohibited during the examination. Return to fullscreen immediately."
        );
      }
    };

    document.addEventListener("fullscreenchange", onFullscreenChange);
    document.addEventListener("webkitfullscreenchange", onFullscreenChange);
    document.addEventListener("mozfullscreenchange", onFullscreenChange);
    document.addEventListener("MSFullscreenChange", onFullscreenChange);

    return () => {
      document.removeEventListener("fullscreenchange", onFullscreenChange);
      document.removeEventListener("webkitfullscreenchange", onFullscreenChange);
      document.removeEventListener("mozfullscreenchange", onFullscreenChange);
      document.removeEventListener("MSFullscreenChange", onFullscreenChange);
    };
  }, [loading, session, isTerminated, violations, maxViolations]);

  // Security events: Tab switch, Blur, Focus, ContextMenu, Copy/Cut/Paste, DevTools
  useEffect(() => {
    if (!session || isTerminated) return;

    const onVisibilityChange = () => {
      if (document.hidden) {
        recordViolation(
          "tab_switch",
          "Tab Switch Detected",
          "You switched away from the active exam tab. All tab switches are logged and audited."
        );
      }
    };

    const onBlur = () => {
      recordViolation(
        "window_blur",
        "Window Lost Focus",
        "The examination browser window lost focus. Clicking outside or switching windows is an integrity violation."
      );
    };

    const onFocus = () => {
      securityApi.logEvent("window_focus", {});
    };

    const onContextMenu = (e: MouseEvent) => {
      e.preventDefault();
      recordViolation(
        "context_menu",
        "Context Menu Blocked",
        "Right-clicking is disabled during the exam."
      );
    };

    const onCopy = (e: ClipboardEvent) => {
      e.preventDefault();
      recordViolation(
        "copy_detected",
        "Copy Attempt Blocked",
        "Copying content out of the exam environment is prohibited."
      );
    };

    const onCut = (e: ClipboardEvent) => {
      e.preventDefault();
      recordViolation(
        "cut_detected",
        "Cut Attempt Blocked",
        "Cutting content out of the exam environment is prohibited."
      );
    };

    const onPaste = (e: ClipboardEvent) => {
      e.preventDefault();
      const length = e.clipboardData?.getData("text")?.length || 0;
      recordViolation(
        "paste_detected",
        "Paste Attempt Blocked",
        "Pasting external code or content into the exam is prohibited.",
        { length }
      );
    };

    const onKeyDown = (e: KeyboardEvent) => {
      // F12
      if (e.key === "F12") {
        e.preventDefault();
        recordViolation("devtools_shortcut", "Developer Tools Attempt", "F12 key is disabled.");
        return;
      }
      // Ctrl+Shift+I / Cmd+Opt+I (DevTools)
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && ["I", "i", "C", "c", "J", "j"].includes(e.key)) {
        e.preventDefault();
        recordViolation("devtools_shortcut", "DevTools Shortcut Attempt", "Developer Tools shortcut was blocked.");
        return;
      }
      // Ctrl+U / Cmd+U (View Source)
      if ((e.ctrlKey || e.metaKey) && ["u", "U"].includes(e.key)) {
        e.preventDefault();
        recordViolation("devtools_shortcut", "View Source Attempt", "View source shortcut is disabled.");
        return;
      }
      // Ctrl+P / Cmd+P (Print)
      if ((e.ctrlKey || e.metaKey) && ["p", "P"].includes(e.key)) {
        e.preventDefault();
        recordViolation("devtools_shortcut", "Print Attempt", "Printing examination is disabled.");
        return;
      }
    };

    document.addEventListener("visibilitychange", onVisibilityChange);
    window.addEventListener("blur", onBlur);
    window.addEventListener("focus", onFocus);
    document.addEventListener("contextmenu", onContextMenu);
    document.addEventListener("copy", onCopy);
    document.addEventListener("cut", onCut);
    document.addEventListener("paste", onPaste);
    window.addEventListener("keydown", onKeyDown);

    return () => {
      document.removeEventListener("visibilitychange", onVisibilityChange);
      window.removeEventListener("blur", onBlur);
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("contextmenu", onContextMenu);
      document.removeEventListener("copy", onCopy);
      document.removeEventListener("cut", onCut);
      document.removeEventListener("paste", onPaste);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [session, isTerminated, violations, maxViolations]);

  // ─── Actions ─────────────────────────────────────────────────────────────────
  const handleTimeExpired = async () => {
    toast.error("Time's up! Exam has ended.", { duration: 5000 });
    securityApi.logEvent("exam_time_expired", {});
    setTimeout(() => router.push("/student/exams"), 3000);
  };

  const handleQuestionChange = async (index: number) => {
    await triggerAutosave(); // Save before switching
    setCurrentQ(index);
    setRunOutput(null);
    setSubmitResult(null);
    if (exam) {
      await loadDraft(exam.questions[index].id, exam.allowed_languages[0]);
    }
  };

  const handleLanguageChange = (lang: string) => {
    setLanguage(lang);
    if (question && !code[question.id]?.[lang]) {
      setCode(prev => ({
        ...prev,
        [question.id]: { ...(prev[question.id] || {}), [lang]: LANG_DEFAULT[lang] || "" },
      }));
    }
  };

  const currentCode = question ? (code[question.id]?.[language] || LANG_DEFAULT[language] || "") : "";

  const handleCodeChange = (value: string | undefined) => {
    if (!question) return;
    setCode(prev => ({
      ...prev,
      [question.id]: { ...(prev[question.id] || {}), [language]: value || "" },
    }));
  };

  const handleRun = async () => {
    if (!question) return;
    setRunLoading(true);
    setOutputTab("output");
    try {
      const res = await submissionsApi.run({
        question_id: question.id,
        language,
        code: currentCode,
        stdin,
      });
      const runId = res.data.data.run_request_id;
      // Poll for result
      let attempts = 0;
      const poll = setInterval(async () => {
        attempts++;
        try {
          const statusRes = await submissionsApi.runStatus(runId);
          const data = statusRes.data.data;
          if (data.verdict !== "pending" && data.verdict !== "running") {
            clearInterval(poll);
            setRunOutput(data);
            setRunLoading(false);
          }
        } catch { clearInterval(poll); setRunLoading(false); }
        if (attempts > 30) { clearInterval(poll); setRunLoading(false); }
      }, 1000);
    } catch (err: any) {
      const msg = err?.response?.data?.errors?.detail || err?.response?.data?.detail || "Run failed. Please check your code and session.";
      toast.error(msg);
      setRunLoading(false);
    }
  };

  const handleSubmit = async () => {
    if (!question) return;
    if (!window.confirm(`Submit your ${language} solution for "${question.title}"?`)) return;
    setSubmitLoading(true);
    setOutputTab("verdict");
    triggerAutosave();
    try {
      const res = await submissionsApi.submit({
        question_id: question.id,
        language,
        code: currentCode,
      });
      const subId = res.data.data.submission_id;
      toast.success("Submitted! Judging...");
      // Poll for verdict
      let attempts = 0;
      const poll = setInterval(async () => {
        attempts++;
        try {
          const statusRes = await submissionsApi.status(subId);
          const data = statusRes.data.data;
          if (data.verdict !== "pending" && data.verdict !== "running") {
            clearInterval(poll);
            setSubmitResult(data);
            setSubmitLoading(false);
            if (data.verdict === "accepted") {
              toast.success("✅ Accepted! Great job!", { duration: 4000 });
            } else {
              toast.error(`${data.verdict.replace(/_/g, " ")}`, { duration: 3000 });
            }
          }
        } catch { clearInterval(poll); setSubmitLoading(false); }
        if (attempts > 60) { clearInterval(poll); setSubmitLoading(false); }
      }, 2000);
    } catch (err: any) {
      const msg = err?.response?.data?.errors?.detail || "Submission failed.";
      toast.error(msg);
      setSubmitLoading(false);
    }
  };

  const handleCompleteExam = async () => {
    if (!window.confirm("Are you sure you want to end and submit the exam?")) return;
    await triggerAutosave();
    try {
      await sessionsApi.complete();
      toast.success("Exam submitted successfully!");
      router.push("/student/exams");
    } catch { toast.error("Failed to submit exam."); }
  };

  // ─── Loading state ───────────────────────────────────────────────────────────
  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="text-center">
          <div className="w-10 h-10 border-2 border-blue-500 border-t-transparent rounded-full animate-spin mx-auto mb-4" />
          <p className="text-slate-400 text-sm">Loading exam...</p>
        </div>
      </div>
    );
  }

  if (!exam || !question) return null;

  const langs = question.allowed_languages || exam.allowed_languages;
  const isDanger = secondsLeft < 300;

  return (
    <div className="min-h-screen flex flex-col bg-[#0a0e1a]">
      {/* ── Top Bar ─────────────────────────────────────────────────────────── */}
      <header className="h-14 border-b border-border/60 bg-card/70 backdrop-blur flex items-center px-4 gap-4 sticky top-0 z-50">
        {/* University logo + Exam title */}
        <div className="flex items-center gap-3 flex-1 min-w-0">
          <img
            src="/Rishihood_University_idxo_lfgcw_2.png"
            alt="RU Logo"
            className="h-7 w-7 object-contain shrink-0"
          />
          <div className="min-w-0">
            <span className="text-sm font-bold text-foreground truncate block">{exam.title}</span>
            <span className="text-[10px] text-primary font-semibold block uppercase tracking-wider">Candidate Workspace</span>
          </div>
        </div>

        {/* Timer */}
        <div className={`flex items-center gap-2 px-4 py-1.5 rounded-xl border font-mono text-sm font-bold
          ${isDanger
            ? "border-primary/50 bg-primary/15 text-primary animate-pulse"
            : "border-border/60 bg-card text-foreground"
          }`}>
          <Clock className="w-3.5 h-3.5" />
          {formatTime(secondsLeft)}
        </div>

        {/* Anti-Cheat Violations Badge */}
        <div
          className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl border text-xs font-semibold font-mono transition-all ${
            violations === 0
              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-500"
              : violations >= maxViolations - 1
              ? "border-destructive/60 bg-destructive/20 text-destructive animate-pulse"
              : "border-amber-500/40 bg-amber-500/15 text-amber-500"
          }`}
          title={`Anti-Cheat Violations: ${violations} of ${maxViolations} permitted strikes`}
        >
          <ShieldAlert className="w-3.5 h-3.5" />
          <span>Strikes: {violations} / {maxViolations}</span>
        </div>

        {/* Fullscreen Button */}
        <button
          onClick={enterFullscreen}
          className="hidden sm:flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-border/60 bg-card hover:bg-muted text-xs font-medium text-foreground transition-colors cursor-pointer"
          title="Toggle Fullscreen"
        >
          <Maximize className="w-3.5 h-3.5 text-primary" /> Fullscreen
        </button>

        {/* Save status */}
        <div className="text-xs text-muted-foreground flex items-center gap-1.5">
          {saveStatus === "saving" && <><Loader2 className="w-3 h-3 animate-spin" /> Saving...</>}
          {saveStatus === "saved" && <><CheckCircle className="w-3 h-3 text-emerald-500" /> Saved</>}
          {saveStatus === "unsaved" && <><span className="w-1.5 h-1.5 rounded-full bg-amber-500" /> Unsaved</>}
        </div>

        {/* End exam */}
        <button
          onClick={handleCompleteExam}
          className="flex items-center gap-1.5 text-xs text-muted-foreground hover:text-destructive border border-border/60 hover:border-destructive/50 px-3 py-1.5 rounded-xl transition-all cursor-pointer"
        >
          <LogOut className="w-3.5 h-3.5" /> End Exam
        </button>
      </header>

      <div className="flex flex-1 min-h-0">
        {/* ── Question Nav Sidebar ──────────────────────────────────────────── */}
        <aside className="w-14 border-r border-border/60 bg-card/40 flex flex-col items-center py-4 gap-2">
          {exam.questions.map((q, i) => (
            <button
              key={q.id}
              onClick={() => handleQuestionChange(i)}
              className={`w-9 h-9 rounded-xl text-xs font-semibold transition-all cursor-pointer
                ${i === currentQ
                  ? "bg-primary text-primary-foreground shadow-sm font-bold"
                  : "text-muted-foreground hover:bg-card hover:text-foreground"
                }`}
            >
              {q.order}
            </button>
          ))}
        </aside>

        {/* ── Main Content ──────────────────────────────────────────────────── */}
        <div className="flex flex-1 min-h-0 overflow-hidden">
          {/* Question Panel */}
          <div className="w-[42%] border-r border-[#1e2d47] overflow-y-auto p-5 space-y-5">
            <div>
              <div className="flex items-center gap-2 mb-3">
                <span className="text-xs text-slate-500 bg-[#0f1629] px-2 py-0.5 rounded-md border border-[#1e2d47]">
                  Q{question.order} · {question.marks} marks
                </span>
                <span className="text-xs text-slate-600">
                  {question.time_limit_ms}ms · {question.memory_limit_mb}MB
                </span>
              </div>
              <h2 className="text-lg font-bold text-slate-100">{question.title}</h2>
            </div>

            <div className="prose prose-invert prose-sm max-w-none">
              <div className="text-slate-300 text-sm leading-relaxed whitespace-pre-wrap">
                {question.statement}
              </div>
              {question.input_format && (
                <div className="mt-4">
                  <h4 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">Input Format</h4>
                  <p className="text-slate-400 text-sm">{question.input_format}</p>
                </div>
              )}
              {question.output_format && (
                <div className="mt-4">
                  <h4 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">Output Format</h4>
                  <p className="text-slate-400 text-sm">{question.output_format}</p>
                </div>
              )}
              {question.constraints && (
                <div className="mt-4">
                  <h4 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">Constraints</h4>
                  <p className="text-slate-400 text-sm font-mono">{question.constraints}</p>
                </div>
              )}
            </div>

            {/* Sample I/O */}
            {(question.sample_input || question.sample_output) && (
              <div className="space-y-3">
                <h4 className="text-xs font-semibold text-slate-400 uppercase tracking-wider">Sample</h4>
                <div className="grid grid-cols-2 gap-3">
                  {question.sample_input && (
                    <div>
                      <p className="text-xs text-slate-500 mb-1">Input</p>
                      <pre className="bg-[#0f1629] border border-[#1e2d47] rounded-lg p-3 text-xs text-slate-300 font-mono overflow-auto">
                        {question.sample_input}
                      </pre>
                    </div>
                  )}
                  {question.sample_output && (
                    <div>
                      <p className="text-xs text-slate-500 mb-1">Output</p>
                      <pre className="bg-[#0f1629] border border-[#1e2d47] rounded-lg p-3 text-xs text-slate-300 font-mono overflow-auto">
                        {question.sample_output}
                      </pre>
                    </div>
                  )}
                </div>
                {question.sample_explanation && (
                  <p className="text-xs text-slate-500 italic">{question.sample_explanation}</p>
                )}
              </div>
            )}

            {/* Question nav */}
            <div className="flex gap-2 pt-2">
              <button
                onClick={() => handleQuestionChange(Math.max(0, currentQ - 1))}
                disabled={currentQ === 0}
                className="flex items-center gap-1 text-xs text-slate-500 hover:text-slate-300 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              >
                <ChevronLeft className="w-3.5 h-3.5" /> Previous
              </button>
              <span className="flex-1" />
              <button
                onClick={() => handleQuestionChange(Math.min(exam.questions.length - 1, currentQ + 1))}
                disabled={currentQ === exam.questions.length - 1}
                className="flex items-center gap-1 text-xs text-slate-500 hover:text-slate-300 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              >
                Next <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          {/* Editor + Output Panel */}
          <div className="flex-1 flex flex-col min-h-0">
            {/* Editor toolbar */}
            <div className="h-12 border-b border-border/60 bg-card/60 flex items-center px-4 gap-3">
              <select
                value={language}
                onChange={e => handleLanguageChange(e.target.value)}
                className="text-xs bg-card border border-border/70 text-foreground rounded-xl px-3 py-1.5 focus:outline-none focus:border-primary font-mono cursor-pointer shadow-xs"
              >
                {langs.map(lang => (
                  <option key={lang} value={lang}>{lang}</option>
                ))}
              </select>
              <span className="flex-1" />
              <button
                onClick={() => triggerAutosave()}
                className="flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground transition-colors cursor-pointer px-2 py-1"
              >
                <Save className="w-3.5 h-3.5" /> Save
              </button>
              <button
                onClick={handleRun}
                disabled={runLoading || submitLoading || (secondsLeft !== null && secondsLeft <= 0)}
                className="flex items-center gap-1.5 text-xs bg-card hover:bg-card/80 border border-border/70 hover:border-emerald-500/50 text-emerald-500 px-3.5 py-1.5 rounded-xl transition-all font-semibold disabled:opacity-50 cursor-pointer shadow-xs disabled:cursor-not-allowed"
                title={secondsLeft !== null && secondsLeft <= 0 ? "Session expired" : "Run code against custom input"}
              >
                {runLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
                Run
              </button>
              <button
                onClick={handleSubmit}
                disabled={submitLoading || runLoading || (secondsLeft !== null && secondsLeft <= 0)}
                className="flex items-center gap-1.5 text-xs bg-primary hover:bg-primary/90 text-primary-foreground px-4 py-1.5 rounded-xl transition-all font-semibold disabled:opacity-50 shadow-md cursor-pointer disabled:cursor-not-allowed"
                title={secondsLeft !== null && secondsLeft <= 0 ? "Session expired" : "Submit solution for scoring"}
              >
                {submitLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
                Submit
              </button>
            </div>

            {/* Expired Session Notice Banner */}
            {secondsLeft !== null && secondsLeft <= 0 && (
              <div className="bg-red-950/80 border-b border-red-800/60 text-red-200 text-xs px-4 py-2.5 flex items-center justify-between gap-3 shrink-0">
                <span className="flex items-center gap-2">
                  <AlertCircle className="w-4 h-4 text-red-400 shrink-0" />
                  Your exam session has expired. Code execution and submissions are closed.
                </span>
                <button
                  onClick={() => router.push("/student/exams")}
                  className="px-3 py-1 bg-red-900 hover:bg-red-800 text-white rounded-lg text-xs font-semibold transition-colors cursor-pointer shrink-0"
                >
                  Return to Dashboard
                </button>
              </div>
            )}

            {/* Monaco Editor */}
            <div className="flex-1 min-h-0">
              <MonacoEditor
                height="100%"
                language={LANG_MAP[language] || "python"}
                value={currentCode}
                onChange={handleCodeChange}
                theme="vs-dark"
                options={{
                  fontSize: 14,
                  fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
                  fontLigatures: true,
                  minimap: { enabled: false },
                  scrollBeyondLastLine: false,
                  padding: { top: 12 },
                  lineNumbers: "on",
                  renderLineHighlight: "line",
                  smoothScrolling: true,
                  cursorBlinking: "smooth",
                  tabSize: 4,
                  contextmenu: false,
                }}
              />
            </div>

            {/* Input / Output Panel */}
            <div className="h-52 border-t border-[#1e2d47] flex flex-col">
              <div className="flex items-center gap-1 border-b border-[#1e2d47] bg-[#0f1629] px-4">
                <button
                  onClick={() => setOutputTab("output")}
                  className={`text-xs px-3 py-2.5 border-b-2 transition-colors ${outputTab === "output"
                    ? "border-blue-500 text-blue-400"
                    : "border-transparent text-slate-500 hover:text-slate-300"
                  }`}
                >
                  <Terminal className="w-3.5 h-3.5 inline mr-1" />Custom Input / Output
                </button>
                <button
                  onClick={() => setOutputTab("verdict")}
                  className={`text-xs px-3 py-2.5 border-b-2 transition-colors ${outputTab === "verdict"
                    ? "border-blue-500 text-blue-400"
                    : "border-transparent text-slate-500 hover:text-slate-300"
                  }`}
                >
                  <BookOpen className="w-3.5 h-3.5 inline mr-1" />Submit Verdict
                </button>
              </div>

              <div className="flex-1 flex min-h-0 overflow-hidden">
                {outputTab === "output" ? (
                  <>
                    <div className="w-1/2 border-r border-[#1e2d47] flex flex-col">
                      <p className="text-xs text-slate-600 px-3 py-1.5 border-b border-[#1e2d47]">stdin</p>
                      <textarea
                        value={stdin}
                        onChange={e => setStdin(e.target.value)}
                        placeholder="Enter custom input..."
                        className="flex-1 bg-transparent text-xs text-slate-300 font-mono p-3 resize-none focus:outline-none placeholder-slate-700"
                      />
                    </div>
                    <div className="w-1/2 flex flex-col overflow-auto">
                      <p className="text-xs text-slate-600 px-3 py-1.5 border-b border-[#1e2d47] shrink-0">stdout</p>
                      {runLoading ? (
                        <div className="flex-1 flex items-center justify-center">
                          <Loader2 className="w-5 h-5 text-blue-500 animate-spin" />
                        </div>
                      ) : runOutput ? (
                        <div className="p-3 space-y-2 overflow-auto">
                          <div className="flex items-center gap-2 mb-2">
                            <VerdictBadge verdict={runOutput.verdict} />
                            {runOutput.time_ms && <span className="text-xs text-slate-600">{runOutput.time_ms}ms</span>}
                          </div>
                          {runOutput.compiler_output && (
                            <pre className="text-xs text-yellow-400 font-mono whitespace-pre-wrap">{runOutput.compiler_output}</pre>
                          )}
                          <pre className="text-xs text-slate-300 font-mono whitespace-pre-wrap">{runOutput.stdout || runOutput.stderr || "(no output)"}</pre>
                        </div>
                      ) : (
                        <p className="text-xs text-slate-700 p-3">Click Run to see output here.</p>
                      )}
                    </div>
                  </>
                ) : (
                  <div className="flex-1 overflow-auto p-4">
                    {submitLoading ? (
                      <div className="flex items-center gap-2 text-sm text-blue-400">
                        <Loader2 className="w-4 h-4 animate-spin" /> Judging your submission...
                      </div>
                    ) : submitResult ? (
                      <div className="space-y-3">
                        <div className="flex items-center gap-3">
                          <VerdictBadge verdict={submitResult.verdict} />
                          {submitResult.score !== null && (
                            <span className="text-sm font-semibold text-slate-300">
                              {submitResult.score}/{question?.marks} pts
                            </span>
                          )}
                          {submitResult.passed_test_cases !== null && (
                            <span className="text-xs text-slate-500">
                              {submitResult.passed_test_cases}/{submitResult.total_test_cases} tests passed
                            </span>
                          )}
                        </div>
                        {submitResult.compiler_output && (
                          <pre className="text-xs text-yellow-400 font-mono bg-[#0f1629] p-3 rounded-lg border border-[#1e2d47] whitespace-pre-wrap overflow-auto max-h-24">
                            {submitResult.compiler_output}
                          </pre>
                        )}
                      </div>
                    ) : (
                      <p className="text-xs text-slate-700">Click Submit to grade your solution.</p>
                    )}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* ── Fullscreen Enforcement Overlay ── */}
      {showFullscreenModal && !isTerminated && (
        <div className="fixed inset-0 z-50 bg-background/90 backdrop-blur-md flex items-center justify-center p-4">
          <div className="bg-card border-2 border-primary/40 rounded-3xl p-6 sm:p-8 max-w-md w-full shadow-2xl text-center space-y-5 animate-in fade-in zoom-in duration-200">
            <div className="w-16 h-16 rounded-2xl bg-primary/10 border border-primary/20 flex items-center justify-center mx-auto text-primary">
              <ShieldAlert className="w-8 h-8" />
            </div>
            <div>
              <h3 className="text-xl font-bold tracking-tight text-foreground">
                Fullscreen Mode Required
              </h3>
              <p className="text-xs text-muted-foreground mt-2 leading-relaxed">
                To guarantee examination integrity, you must remain in fullscreen mode throughout this assessment.
              </p>
            </div>
            <div className="bg-muted/40 p-3.5 rounded-2xl border border-border/60 text-left text-xs space-y-2 font-medium text-muted-foreground">
              <p className="flex items-center gap-2 text-foreground font-semibold">
                <AlertTriangle className="w-4 h-4 text-amber-500 shrink-0" />
                Anti-Cheating Rules:
              </p>
              <p>• Switching browser tabs or applications is tracked as a security strike.</p>
              <p>• Exiting fullscreen will record an integrity violation.</p>
              <p>• Reaching <span className="text-destructive font-bold">{maxViolations} violations</span> will automatically submit your exam.</p>
            </div>
            <button
              onClick={enterFullscreen}
              className="w-full bg-primary hover:bg-primary/90 text-primary-foreground font-semibold py-3 px-4 rounded-xl text-sm shadow-md transition-all flex items-center justify-center gap-2 cursor-pointer"
            >
              <Maximize className="w-4 h-4" />
              <span>Enter Fullscreen & {session ? "Resume" : "Begin"} Examination</span>
            </button>
          </div>
        </div>
      )}

      {/* ── Security Violation Warning Dialog ── */}
      {showViolationModal && latestViolation && !isTerminated && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-card border-2 border-destructive/50 rounded-3xl p-6 sm:p-7 max-w-md w-full shadow-2xl space-y-4 animate-in fade-in zoom-in duration-150">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <div className="w-10 h-10 rounded-xl bg-destructive/15 border border-destructive/30 flex items-center justify-center text-destructive">
                  <ShieldAlert className="w-5 h-5" />
                </div>
                <div>
                  <h4 className="text-base font-bold text-foreground">
                    Security Warning Recorded
                  </h4>
                  <p className="text-xs text-destructive font-semibold">
                    Strike {latestViolation.count} of {maxViolations}
                  </p>
                </div>
              </div>
              <span className="text-[11px] font-mono px-2 py-0.5 rounded-md bg-muted text-muted-foreground border border-border">
                {latestViolation.type}
              </span>
            </div>

            <div className="p-3.5 bg-destructive/10 border border-destructive/25 rounded-2xl">
              <p className="text-xs font-semibold text-destructive">
                {latestViolation.title}
              </p>
              <p className="text-xs text-foreground/80 mt-1 leading-relaxed">
                {latestViolation.message}
              </p>
            </div>

            <p className="text-xs text-muted-foreground leading-relaxed">
              All answers have been autosaved. Remaining strikes allowed:{" "}
              <strong className="text-foreground">{Math.max(0, maxViolations - latestViolation.count)}</strong>.
              If you reach {maxViolations} strikes, your exam will be terminated immediately.
            </p>

            <button
              onClick={() => {
                setShowViolationModal(false);
                if (typeof document !== "undefined" && !document.fullscreenElement) {
                  enterFullscreen();
                }
              }}
              className="w-full bg-primary hover:bg-primary/90 text-primary-foreground font-semibold py-2.5 px-4 rounded-xl text-xs transition-all cursor-pointer"
            >
              I Understand — Return to Exam
            </button>
          </div>
        </div>
      )}

      {/* ── Auto-Submitted / Terminated Screen ── */}
      {isTerminated && (
        <div className="fixed inset-0 z-50 bg-background/95 backdrop-blur-lg flex items-center justify-center p-4">
          <div className="bg-card border-2 border-destructive rounded-3xl p-8 max-w-lg w-full shadow-2xl text-center space-y-5 animate-in fade-in zoom-in duration-200">
            <div className="w-16 h-16 rounded-2xl bg-destructive/20 border border-destructive/40 flex items-center justify-center mx-auto text-destructive animate-pulse">
              <AlertCircle className="w-8 h-8" />
            </div>
            <div>
              <h2 className="text-2xl font-bold tracking-tight text-destructive">
                Exam Terminated & Flagged
              </h2>
              <p className="text-xs font-medium text-foreground/80 mt-2 leading-relaxed">
                {terminationReason || "Your exam attempt has exceeded the allowable security violation limit."}
              </p>
            </div>
            <div className="bg-muted/40 p-4 rounded-2xl border border-border text-xs text-muted-foreground text-left space-y-1.5 font-mono">
              <p>• Final answers automatically preserved and submitted.</p>
              <p>• Audit log containing timestamps and event types recorded.</p>
              <p>• Session marked for administrative / academic integrity review.</p>
            </div>
            <button
              onClick={() => router.replace("/student/exams")}
              className="w-full bg-primary hover:bg-primary/90 text-primary-foreground font-semibold py-3 px-4 rounded-xl text-xs shadow-md transition-all cursor-pointer"
            >
              Return to Candidate Workspace
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
