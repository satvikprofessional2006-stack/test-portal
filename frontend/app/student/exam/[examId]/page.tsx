"use client";

import { useEffect, useRef, useState, useCallback } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import dynamic from "next/dynamic";
import { useAuthStore } from "@/lib/store";
import { sessionsApi, submissionsApi, examsApi, securityApi } from "@/lib/api";
import toast from "react-hot-toast";
import {
  Play, Send, Save, ChevronLeft, ChevronRight, ChevronDown, ChevronUp,
  Clock, Code2, CheckCircle, XCircle, AlertCircle,
  Terminal, BookOpen, Loader2, LogOut, ShieldAlert,
  Maximize, AlertTriangle, Lock, Shield, Folder, Monitor,
  Download, RefreshCw, FileText
} from "lucide-react";
import SubmissionResultPanel from "@/components/SubmissionResultPanel";
import ConfirmModal, { type ConfirmModalState } from "@/components/ConfirmModal";
import UniversalStudentAnswerWorkspace from "@/components/UniversalStudentAnswerWorkspace";
import DjangoFileTree from "@/components/DjangoFileTree";
import ResizablePanes, { DragHandle, RowDragHandle } from "@/components/ResizablePanes";
import DjangoPreviewPane, { type DjangoPreviewPaneHandle } from "@/components/DjangoPreviewPane";
import VSCodeWorkspace, { type VSCodeWorkspaceHandle } from "@/components/VSCodeWorkspace";
import {
  QuestionType,
  UniversalTypeConfig,
  UniversalAnswerPayload,
  UniversalEvaluationResult,
} from "@/lib/api";

// Monaco loaded dynamically (SSR-safe)
const MonacoEditor = dynamic(() => import("@monaco-editor/react"), { ssr: false });

const QUESTION_TYPE_TAGS: Record<string, { label: string; short: string; color: string }> = {
  mcq_single: { label: "Single Choice", short: "MCQ", color: "bg-purple-500/10 text-purple-400 border-purple-500/20" },
  mcq_multi: { label: "Multiple Select", short: "Multi", color: "bg-amber-500/10 text-amber-400 border-amber-500/20" },
  true_false: { label: "True / False", short: "T/F", color: "bg-cyan-500/10 text-cyan-400 border-cyan-500/20" },
  fill_blank: { label: "Fill in Blanks", short: "Blank", color: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20" },
  short_answer: { label: "Short Answer", short: "Short", color: "bg-blue-500/10 text-blue-400 border-blue-500/20" },
  long_answer: { label: "Long Answer", short: "Long", color: "bg-indigo-500/10 text-indigo-400 border-indigo-500/20" },
  numerical: { label: "Numerical", short: "Num", color: "bg-orange-500/10 text-orange-400 border-orange-500/20" },
  coding: { label: "Coding", short: "Code", color: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20" },
  // Fix 5: Add sql and django question type tags
  sql:    { label: "SQL / MySQL", short: "SQL", color: "bg-sky-500/10 text-sky-400 border-sky-500/20" },
  django: { label: "Django", short: "Django", color: "bg-green-500/10 text-green-400 border-green-500/20" },
};

// ─── Types ────────────────────────────────────────────────────────────────────
interface Question {
  id: number;
  order: number;
  title: string;
  statement: string;
  question_type?: QuestionType | string;
  type_config?: UniversalTypeConfig | any;
  marks: number;
  negative_marks?: number;
  difficulty?: string;
  input_format?: string;
  output_format?: string;
  constraints?: string;
  notes?: string;
  sample_input?: string;
  sample_output?: string;
  sample_explanation?: string;
  time_limit_ms?: number;
  memory_limit_mb?: number;
  allowed_languages?: string[] | null;
  sample_test_cases?: { id: number; input_data: string; expected_output: string }[];
}

interface Exam {
  id: number;
  title: string;
  instructions: string;
  duration_seconds: number;
  scheduled_start?: string;
  scheduled_end?: string;
  early_login_minutes?: number;
  login_window_start?: string;
  can_student_enter?: boolean;
  questions_unlocked?: boolean;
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
  typescript: "typescript",
  ts: "typescript",
  cpp: "cpp",
  cpp17: "cpp",
  c: "c",
  java: "java",
  go: "go",
  rust: "rust",
  csharp: "csharp",
  cs: "csharp",
  kotlin: "kotlin",
  kt: "kotlin",
  r: "r",
  php: "php",
  sql: "sql",
  mysql: "sql",
  django: "python",
};

const CANONICAL_LANG_NAMES: Record<string, string> = {
  python: "Python 3",
  python3: "Python 3",
  c: "C",
  cpp: "C++17",
  cpp17: "C++17",
  java: "Java 17",
  javascript: "JavaScript",
  js: "JavaScript",
  typescript: "TypeScript",
  ts: "TypeScript",
  go: "Go",
  rust: "Rust",
  csharp: "C#",
  cs: "C#",
  kotlin: "Kotlin",
  kt: "Kotlin",
  r: "R",
  php: "PHP",
  sql: "SQL / MySQL",
  mysql: "SQL / MySQL",
  django: "Django Framework",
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
    if (input) {
        console.log(input);
    }
}

main();
`,
  typescript: `// Write your TypeScript solution here
import * as fs from 'fs';

function main() {
    const input = fs.readFileSync(0, 'utf-8').trim();
    if (input) {
        console.log(input);
    }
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
  go: `package main

import (
    "bufio"
    "fmt"
    "os"
)

func main() {
    scanner := bufio.NewScanner(os.Stdin)
    for scanner.Scan() {
        fmt.Println(scanner.Text())
    }
}
`,
  rust: `use std::io::{self, BufRead};

fn main() {
    let stdin = io::stdin();
    for line in stdin.lock().lines() {
        if let Ok(l) = line {
            println!("{}", l);
        }
    }
}
`,
  csharp: `using System;

class Program {
    static void Main(string[] args) {
        string line;
        while ((line = Console.ReadLine()) != null) {
            Console.WriteLine(line);
        }
    }
}
`,
  kotlin: `import java.util.Scanner

fun main() {
    val scanner = Scanner(System.\`in\`)
    while (scanner.hasNextLine()) {
        println(scanner.nextLine())
    }
}
`,
  r: `# Read from standard input
lines <- readLines("stdin")
cat(paste(lines, collapse = "\n"), "\n")
`,
  php: `<?php
// Write your PHP solution here
$input = stream_get_contents(STDIN);
echo $input;
?>
`,
  sql: `-- Write your SQL query here
SELECT * FROM table_name;
`,
  django: `# Write your Django application logic / models / views here
from django.db import models
from django.http import JsonResponse

# Define models or views as required by the question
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

function getMonacoLanguageForPath(filePath: string): string {
  if (filePath.endsWith(".py")) return "python";
  if (filePath.endsWith(".html") || filePath.endsWith(".htm")) return "html";
  if (filePath.endsWith(".css")) return "css";
  if (filePath.endsWith(".js") || filePath.endsWith(".jsx")) return "javascript";
  if (filePath.endsWith(".ts") || filePath.endsWith(".tsx")) return "typescript";
  if (filePath.endsWith(".json")) return "json";
  if (filePath.endsWith(".txt") || filePath.endsWith(".md")) return "plaintext";
  if (filePath.endsWith(".sql")) return "sql";
  return "plaintext";
}

function isMultiFileQuestion(q?: Question | null): boolean {
  if (!q) return false;
  return (
    q.question_type === "django" ||
    q.type_config?.scaffold_mode === "multi_file" ||
    (Array.isArray(q.type_config?.starter_files) && q.type_config.starter_files.length > 0)
  );
}

function getStarterFiles(q?: Question | null): Record<string, string> {
  if (!q) return {};
  const res: Record<string, string> = {};
  if (Array.isArray(q.type_config?.starter_files)) {
    q.type_config.starter_files.forEach((f: any) => {
      if (f && f.path) {
        res[f.path] = f.content || "";
      }
    });
  }
  return res;
}

function getStarterCode(q?: Question | null, lang?: string): string {
  if (!q || !lang) return "";
  if (q.type_config?.starter_code) {
    if (typeof q.type_config.starter_code === "string") {
      return q.type_config.starter_code;
    }
    if (typeof q.type_config.starter_code === "object") {
      return q.type_config.starter_code[lang] || q.type_config.starter_code["default"] || LANG_DEFAULT[lang] || "";
    }
  }
  return LANG_DEFAULT[lang] || "";
}

export default function ExamPage() {
  const { examId } = useParams<{ examId: string }>();
  const router = useRouter();
  const { user, hasHydrated } = useAuthStore();
  const hasInitializedRef = useRef(false);

  // Exam state
  const [exam, setExam] = useState<Exam | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [currentQ, setCurrentQ] = useState(0);
  const [loading, setLoading] = useState(true);

  // Editor state
  const [language, setLanguage] = useState("python3");
  const [code, setCode] = useState<Record<string, Record<string, string>>>({}); // {qId: {lang: code}}
  const [multiFiles, setMultiFiles] = useState<Record<number, Record<string, string>>>({}); // {qId: {path: content}}
  const [activeFilePath, setActiveFilePath] = useState<Record<number, string>>({}); // {qId: path}
  const [stdin, setStdin] = useState("");

  // UI panels
  const [outputTab, setOutputTab] = useState<"output" | "verdict">("output");

  // Django workspace pane widths (px). previewWidth=0 means preview is collapsed.
  const [treeWidth, setTreeWidth] = useState(224);
  const [previewWidth, setPreviewWidth] = useState(0); // 0 = hidden (Stage 3 will open it)

  // Resizable Examination Workspace state
  // Controls split between Question panel and Workspace panel (Coding, SQL, Django, Objective)
  const [questionPaneWidth, setQuestionPaneWidth] = useState<number>(480);
  const qWidthOrigin = useRef<{ startX: number; startW: number } | null>(null);

  // Controls height of bottom Input / Output panel in Coding & SQL (px)
  const [outputPaneHeight, setOutputPaneHeight] = useState<number>(208);
  const outHeightOrigin = useRef<{ startY: number; startH: number } | null>(null);

  // Pointer drag callbacks for Question ↔ Workspace split
  const onQuestionDragDown = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    qWidthOrigin.current = { startX: e.clientX, startW: questionPaneWidth };
    (e.currentTarget as HTMLDivElement).setPointerCapture(e.pointerId);
  }, [questionPaneWidth]);

  const onQuestionDragMove = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    if (!qWidthOrigin.current) return;
    const maxAllowed = typeof window !== "undefined" ? Math.max(300, window.innerWidth - 380) : 800;
    const next = Math.min(
      maxAllowed,
      Math.max(260, qWidthOrigin.current.startW + (e.clientX - qWidthOrigin.current.startX))
    );
    setQuestionPaneWidth(next);
  }, []);

  const onQuestionDragUp = useCallback(() => {
    qWidthOrigin.current = null;
  }, []);

  // Pointer drag callbacks for Editor ↔ Output / Verdict bottom split
  const onOutputDragDown = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    outHeightOrigin.current = { startY: e.clientY, startH: outputPaneHeight };
    (e.currentTarget as HTMLDivElement).setPointerCapture(e.pointerId);
  }, [outputPaneHeight]);

  const onOutputDragMove = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    if (!outHeightOrigin.current) return;
    // Dragging handle up -> smaller clientY -> larger output pane
    const next = Math.min(
      480,
      Math.max(100, outHeightOrigin.current.startH - (e.clientY - outHeightOrigin.current.startY))
    );
    setOutputPaneHeight(next);
  }, []);

  const onOutputDragUp = useCallback(() => {
    outHeightOrigin.current = null;
  }, []);

  // Controls collapse state of bottom Input / Output panel
  const [isOutputCollapsed, setIsOutputCollapsed] = useState<boolean>(false);
  const prevOutputHeightRef = useRef<number>(208);

  const toggleOutputCollapse = useCallback(() => {
    setIsOutputCollapsed((collapsed) => {
      if (!collapsed) {
        prevOutputHeightRef.current = outputPaneHeight;
        return true;
      } else {
        setOutputPaneHeight(prevOutputHeightRef.current || 208);
        return false;
      }
    });
  }, [outputPaneHeight]);

  // Controls split between stdin and stdout in the Custom Input / Output panel (px)
  const [stdinPaneWidth, setStdinPaneWidth] = useState<number>(340);
  const stdinWidthOrigin = useRef<{ startX: number; startW: number } | null>(null);

  const onStdinDragDown = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    stdinWidthOrigin.current = { startX: e.clientX, startW: stdinPaneWidth };
    (e.currentTarget as HTMLDivElement).setPointerCapture(e.pointerId);
  }, [stdinPaneWidth]);

  const onStdinDragMove = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    if (!stdinWidthOrigin.current) return;
    const next = Math.min(
      700,
      Math.max(120, stdinWidthOrigin.current.startW + (e.clientX - stdinWidthOrigin.current.startX))
    );
    setStdinPaneWidth(next);
  }, []);

  const onStdinDragUp = useCallback(() => {
    stdinWidthOrigin.current = null;
  }, []);

  const [runOutput, setRunOutput] = useState<any>(null);
  const [submitResult, setSubmitResult] = useState<any>(null);
  const [submissionStatus, setSubmissionStatus] = useState<"idle" | "pending" | "running" | "completed" | "error">("idle");
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [knownTotalTestCases, setKnownTotalTestCases] = useState<Record<number, number>>({});
  const submitPollRef = useRef<NodeJS.Timeout | null>(null);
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

  // Fix 1: Confirmation modal state — replaces all window.confirm() to prevent blur/focus violations
  const [confirmModal, setConfirmModal] = useState<ConfirmModalState | null>(null);

  // Timer
  const [secondsLeft, setSecondsLeft] = useState(0);
  const timerRef = useRef<NodeJS.Timeout | null>(null);

  // Early Login Window Lobby Countdown
  const [secondsUntilStart, setSecondsUntilStart] = useState<number>(0);

  // Autosave
  const [saveStatus, setSaveStatus] = useState<"saved" | "saving" | "unsaved" | "error">("saved");
  const autosaveRef = useRef<NodeJS.Timeout | null>(null);
  const heartbeatRef = useRef<NodeJS.Timeout | null>(null);
  const retryAutosaveRef = useRef<NodeJS.Timeout | null>(null);

  // Universal Question & Answer state
  const [universalAnswers, setUniversalAnswers] = useState<Record<number, UniversalAnswerPayload>>({});
  const [answeredQuestions, setAnsweredQuestions] = useState<Set<number>>(new Set());
  const [universalSubmissions, setUniversalSubmissions] = useState<Record<number, UniversalEvaluationResult>>({});
  const [submittingObjective, setSubmittingObjective] = useState(false);
  const universalAutosaveTimeoutRef = useRef<NodeJS.Timeout | null>(null);

  // Protected exam browser-block state
  const [clientRequired, setClientRequired] = useState(false);
  const [launchingApp, setLaunchingApp] = useState(false);

  const handleLaunchFromBrowserLock = async () => {
    try {
      setLaunchingApp(true);
      const res = await sessionsApi.getLaunchTicket(Number(examId));
      const ticket = res.data?.data?.ticket;
      if (!ticket) throw new Error("Could not acquire launch ticket.");
      const origin = typeof window !== "undefined" ? window.location.origin : "";
      window.location.href = `examportal://protected-exam/${examId}?ticket=${encodeURIComponent(ticket)}&server=${encodeURIComponent(origin)}`;
      toast.success("Opening Institutional Exam Client...");
    } catch (err: any) {
      toast.error(err.response?.data?.errors?.detail || err.message || "Failed to launch exam client.");
    } finally {
      setLaunchingApp(false);
    }
  };

  // Ref to the DjangoPreviewPane so we can call stopAndReset() on question change / exam finish
  const previewPaneRef = useRef<DjangoPreviewPaneHandle | null>(null);
  // Ref to the VSCodeWorkspace so we can sync files / stop container on question change / exam submit
  const vscodeWorkspaceRef = useRef<VSCodeWorkspaceHandle | null>(null);
  // Editor mode for multi-file/project questions: "vscode" (default) or "classic" (Monaco + FileTree)
  const [multiFileEditorMode, setMultiFileEditorMode] = useState<"vscode" | "classic">("vscode");

  const question = exam?.questions[currentQ];

  // Cleanup submission poll interval and autosave timeout on unmount
  useEffect(() => {
    return () => {
      if (submitPollRef.current) {
        clearInterval(submitPollRef.current);
        submitPollRef.current = null;
      }
      if (universalAutosaveTimeoutRef.current) {
        clearTimeout(universalAutosaveTimeoutRef.current);
        universalAutosaveTimeoutRef.current = null;
      }
    };
  }, []);

  // Lobby countdown effect
  useEffect(() => {
    if (secondsUntilStart <= 0) return;
    const interval = setInterval(() => {
      setSecondsUntilStart((prev) => {
        if (prev <= 1) {
          clearInterval(interval);
          // Unlock questions immediately when scheduled start arrives
          initExam();
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => clearInterval(interval);
  }, [secondsUntilStart]);

  // ─── Initialise ─────────────────────────────────────────────────────────────
  useEffect(() => {
    if (!hasHydrated) return;
    if (!user || user.role !== "student") { router.replace("/login"); return; }
    if (!hasInitializedRef.current) {
      hasInitializedRef.current = true;
      initExam();
    }
  }, [examId, hasHydrated, user]);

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

      // Check if candidate entered during early login window (before scheduled start)
      if (examData.scheduled_start) {
        const startTime = new Date(examData.scheduled_start).getTime();
        const diffSeconds = Math.max(0, Math.floor((startTime - Date.now()) / 1000));
        setSecondsUntilStart(diffSeconds);
      }

      if (sessionData.is_flagged || (sessionData.violation_count && sessionData.violation_count >= limit)) {
        setIsTerminated(true);
        setTerminationReason(sessionData.flag_reason || "Exam attempt has reached the maximum allowed security violations.");
      } else {
        setIsTerminated(false);
        setTerminationReason("");
        // Check fullscreen status on startup
        if (typeof document !== "undefined" && !document.fullscreenElement) {
          setShowFullscreenModal(true);
        }
      }

      // Resume on the exact question the student was on ("on the same note")
      const targetQIndex = sessionData.current_question_order && sessionData.current_question_order > 0
        ? Math.min(examData.questions.length - 1, Math.max(0, sessionData.current_question_order - 1))
        : 0;
      setCurrentQ(targetQIndex);

      // Load saved drafts for current/resumed question
      if (examData.questions.length > 0) {
        const targetQ = examData.questions[targetQIndex];
        const qType = targetQ.question_type;
        if (!qType || ["coding", "sql", "django"].includes(qType)) {
          await loadDraft(targetQ.id, examData.allowed_languages[0], examData.questions);
        }
        // Always attempt universal draft load (no-op if coding and server returns empty)
        try {
          const uRes = await sessionsApi.getAnswerDrafts(sessionData.id, targetQ.id);
          const rawData = uRes.data.data || uRes.data;
          const drafts = Array.isArray(rawData) ? rawData : [rawData];
          const draft = drafts.find((d: any) => d && d.question === targetQ.id) || drafts[0];
          if (draft && draft.answer_payload) {
            setUniversalAnswers(prev => ({ ...prev, [targetQ.id]: draft.answer_payload }));
            if (draft.answer_payload.files) {
              setMultiFiles(prev => ({ ...prev, [targetQ.id]: draft.answer_payload.files }));
            }
          }
        } catch {}
      }

      setLoading(false);
    } catch (err: any) {
      const code = err?.response?.data?.errors?.code;
      const msg = err?.response?.data?.errors?.detail || "Failed to enter exam.";
      if (code === "EXAM_CLIENT_REQUIRED") {
        setClientRequired(true);
        setLoading(false);
        return;
      }
      toast.error(msg);
      router.push("/student/exams");
    }
  };

  const loadDraft = async (questionId: number, defaultLang: string, questionsList?: Question[]) => {
    const questions = questionsList || exam?.questions;
    const targetQ = questions?.find(q => q.id === questionId);
    const isMulti = isMultiFileQuestion(targetQ);

    if (isMulti) {
      let cachedFiles: Record<string, string> | null = null;
      let cachedTime = 0;
      try {
        const key = `exam_${examId}_q_${questionId}_multifile`;
        const raw = localStorage.getItem(key);
        if (raw) {
          const parsed = JSON.parse(raw);
          if (parsed.files) {
            cachedFiles = parsed.files;
            cachedTime = parsed.timestamp || 0;
          }
        }
      } catch {}

      try {
        const res = await sessionsApi.drafts(questionId);
        const drafts: any[] = res.data.data || [];
        const primary = drafts.find(d => d.is_primary_language) || drafts[0];

        if (primary && primary.code) {
          try {
            const parsed = JSON.parse(primary.code);
            if (parsed && typeof parsed.files === "object") {
              const serverTime = new Date(primary.updated_at || 0).getTime();
              if (cachedFiles && cachedTime > serverTime) {
                setMultiFiles(prev => ({ ...prev, [questionId]: cachedFiles! }));
                toast.success("Recovered multi-file project from local cache.", { icon: "💾" });
              } else {
                setMultiFiles(prev => ({ ...prev, [questionId]: parsed.files }));
              }
              return;
            }
          } catch {}
        }
      } catch {}

      if (cachedFiles) {
        setMultiFiles(prev => ({ ...prev, [questionId]: cachedFiles! }));
        toast.success("Loaded project from offline backup.", { icon: "💾" });
        return;
      }

      // Initialize with faculty starter files
      const starter = getStarterFiles(targetQ);
      setMultiFiles(prev => ({ ...prev, [questionId]: starter }));
      return;
    }

    try {
      const res = await sessionsApi.drafts(questionId);
      const drafts: any[] = res.data.data || [];
      const primary = drafts.find(d => d.is_primary_language) || drafts[0];

      // Check local cache for recovery
      let cachedCode = "";
      let cachedTime = 0;
      try {
        const key = `exam_${examId}_q_${questionId}_draft`;
        const raw = localStorage.getItem(key);
        if (raw) {
          const parsed = JSON.parse(raw);
          cachedCode = parsed.code || "";
          cachedTime = parsed.timestamp || 0;
        }
      } catch {}

      if (primary) {
        let activeCode = primary.code;
        const serverTime = new Date(primary.updated_at || 0).getTime();
        if (cachedCode && cachedTime > serverTime) {
          activeCode = cachedCode;
          toast.success("Recovered latest draft from offline cache.", { icon: "💾" });
        }
        setLanguage(primary.language);
        setCode(prev => ({
          ...prev,
          [questionId]: { ...(prev[questionId] || {}), [primary.language]: activeCode },
        }));
      } else if (cachedCode) {
        const lang = defaultLang || "python";
        setLanguage(lang);
        setCode(prev => ({
          ...prev,
          [questionId]: { ...(prev[questionId] || {}), [lang]: cachedCode },
        }));
        toast.success("Recovered draft from offline cache.", { icon: "💾" });
      } else {
        const lang = defaultLang || "python";
        setLanguage(lang);
        const starter = getStarterCode(targetQ, lang);
        setCode(prev => ({
          ...prev,
          [questionId]: { ...(prev[questionId] || {}), [lang]: starter },
        }));
      }
    } catch {
      // Offline fallback: check local storage directly
      try {
        const key = `exam_${examId}_q_${questionId}_draft`;
        const raw = localStorage.getItem(key);
        if (raw) {
          const parsed = JSON.parse(raw);
          const lang = parsed.language || defaultLang || "python";
          setLanguage(lang);
          setCode(prev => ({
            ...prev,
            [questionId]: { ...(prev[questionId] || {}), [lang]: parsed.code || "" },
          }));
          toast.success("Loaded draft from offline backup.", { icon: "💾" });
          return;
        }
      } catch {}

      const lang = defaultLang || "python";
      setLanguage(lang);
      const starter = getStarterCode(targetQ, lang);
      setCode(prev => ({
        ...prev,
        [questionId]: { ...(prev[questionId] || {}), [lang]: starter },
      }));
    }
  };

  // ─── Universal Draft Loader ─────────────────────────────────────────────────
  const loadUniversalDraft = async (questionId: number) => {
    if (!session) return;
    try {
      const res = await sessionsApi.getAnswerDrafts(session.id, questionId);
      const rawData = res.data.data || res.data;
      const drafts = Array.isArray(rawData) ? rawData : [rawData];
      const draft = drafts.find((d: any) => d && d.question === questionId) || drafts[0];
      if (draft && draft.answer_payload) {
        setUniversalAnswers(prev => ({ ...prev, [questionId]: draft.answer_payload }));
        if (draft.answer_payload.files) {
          setMultiFiles(prev => ({ ...prev, [questionId]: draft.answer_payload.files }));
        }
      }
    } catch {
      // Offline fallback
      try {
        const key = `exam_${examId}_uq_${questionId}_draft`;
        const raw = localStorage.getItem(key);
        if (raw) {
          const parsed = JSON.parse(raw);
          if (parsed.answer) {
            setUniversalAnswers(prev => ({ ...prev, [questionId]: parsed.answer }));
            if (parsed.answer.files) {
              setMultiFiles(prev => ({ ...prev, [questionId]: parsed.answer.files }));
            }
          }
        }
      } catch {}
    }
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
    setSaveStatus("saving");

    if (isMultiFileQuestion(question)) {
      const currentFiles = multiFiles[question.id] || getStarterFiles(question);
      // 1. Immediately cache locally for offline fault tolerance
      try {
        const key = `exam_${examId}_q_${question.id}_multifile`;
        localStorage.setItem(key, JSON.stringify({
          files: currentFiles,
          timestamp: Date.now(),
        }));
      } catch {}

      // 2. Persist to server via universal draft and code draft
      try {
        if (session) {
          await sessionsApi.saveAnswerDraft(session.id, {
            question_id: question.id,
            answer: { files: currentFiles },
          });
        }
        await sessionsApi.autosave({
          question_id: question.id,
          language: "python",
          code: JSON.stringify({ files: currentFiles }),
          is_primary_language: true,
        });
        setSaveStatus("saved");
        if (retryAutosaveRef.current) {
          clearInterval(retryAutosaveRef.current);
          retryAutosaveRef.current = null;
        }
      } catch {
        setSaveStatus("error");
        if (!retryAutosaveRef.current) {
          retryAutosaveRef.current = setInterval(() => {
            triggerAutosave();
          }, 5000);
        }
      }
      return;
    }

    const currentCode = code[question.id]?.[language] || getStarterCode(question, language);
    // 1. Immediately cache locally for offline fault tolerance
    try {
      const key = `exam_${examId}_q_${question.id}_draft`;
      localStorage.setItem(key, JSON.stringify({
        code: currentCode,
        language,
        timestamp: Date.now(),
      }));
    } catch {}

    // 2. Persist to server
    try {
      await sessionsApi.autosave({
        question_id: question.id,
        language,
        code: currentCode,
        is_primary_language: true,
      });
      setSaveStatus("saved");
      if (retryAutosaveRef.current) {
        clearInterval(retryAutosaveRef.current);
        retryAutosaveRef.current = null;
      }
    } catch {
      setSaveStatus("error");
      // Schedule automatic retry every 5s until server connection restored
      if (!retryAutosaveRef.current) {
        retryAutosaveRef.current = setInterval(() => {
          triggerAutosave();
        }, 5000);
      }
    }
  }, [examId, session, question, language, code, multiFiles]);

  useEffect(() => {
    setSaveStatus("unsaved");
    if (autosaveRef.current) clearTimeout(autosaveRef.current);
    autosaveRef.current = setTimeout(triggerAutosave, 3000);
    return () => { if (autosaveRef.current) clearTimeout(autosaveRef.current); };
  }, [code, language, multiFiles]);

  // Automatic retry when network reconnects
  useEffect(() => {
    const handleOnline = () => {
      if (saveStatus === "error") {
        triggerAutosave();
      }
    };
    window.addEventListener("online", handleOnline);
    return () => window.removeEventListener("online", handleOnline);
  }, [saveStatus, triggerAutosave]);

  // ─── Universal Answer Autosave ────────────────────────────────────────────
  const triggerUniversalAutosave = useCallback(async (questionId: number, payload: UniversalAnswerPayload) => {
    if (!session) return;
    setSaveStatus("saving");
    // 1. Cache locally first
    try {
      const key = `exam_${examId}_uq_${questionId}_draft`;
      localStorage.setItem(key, JSON.stringify({ answer: payload, timestamp: Date.now() }));
    } catch {}
    // 2. Persist to server
    try {
      await sessionsApi.saveAnswerDraft(session.id, { question_id: questionId, answer: payload });
      setSaveStatus("saved");
    } catch {
      setSaveStatus("error");
    }
  }, [examId, session]);

  const handleUniversalAnswerChange = useCallback((newPayload: UniversalAnswerPayload, immediateAutosave?: boolean) => {
    if (!question) return;
    const qId = question.id;
    setUniversalAnswers(prev => ({ ...prev, [qId]: newPayload }));
    // Mark question as answered if payload has any content
    const hasContent = Object.values(newPayload).some(
      v => v !== undefined && v !== null && v !== "" && !(Array.isArray(v) && v.length === 0)
    );
    if (hasContent) setAnsweredQuestions(prev => new Set([...prev, qId]));
    setSaveStatus("unsaved");
    if (immediateAutosave) {
      triggerUniversalAutosave(qId, newPayload);
    } else {
      if (universalAutosaveTimeoutRef.current) clearTimeout(universalAutosaveTimeoutRef.current);
      universalAutosaveTimeoutRef.current = setTimeout(() => triggerUniversalAutosave(qId, newPayload), 2000);
    }
  }, [question, triggerUniversalAutosave]);

  const handleUniversalSubmitAnswer = async () => {
    if (!question || !session) return;
    const payload = universalAnswers[question.id] || {};
    // Fix 1: Use ConfirmModal instead of window.confirm() to avoid triggering blur violation
    setConfirmModal({
      title: "Submit Answer",
      message: `Submit your answer for "${question.title}"?\n\nYou can revisit this question before ending the exam.`,
      confirmLabel: "Submit Answer",
      variant: "neutral",
      onConfirm: async () => {
        setSubmittingObjective(true);
        setSaveStatus("saving");
        try {
          await sessionsApi.saveAnswerDraft(session.id, { question_id: question.id, answer: payload });
          const res = await sessionsApi.submitAnswer(session.id, { question_id: question.id, answer: payload });
          const result: UniversalEvaluationResult = res.data.data || res.data;
          setUniversalSubmissions(prev => ({ ...prev, [question.id]: result }));
          setAnsweredQuestions(prev => new Set([...prev, question.id]));
          setSaveStatus("saved");
          if (result.is_correct === true) {
            toast.success("✅ Correct!", { duration: 3000 });
          } else if (result.is_correct === false) {
            toast.error("❌ Incorrect.", { duration: 3000 });
          } else {
            toast.success("Answer submitted!", { duration: 3000 });
          }
        } catch (err: any) {
          const msg = err?.response?.data?.errors?.detail || err?.response?.data?.detail || "Failed to submit answer.";
          toast.error(msg);
          setSaveStatus("error");
        } finally {
          setSubmittingObjective(false);
        }
      },
    });
  };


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
    // Stop preview if running so the container is cleaned up
    try { await previewPaneRef.current?.stopAndReset(); } catch {}
    toast.error("Time's up! Exam has ended.", { duration: 5000 });
    securityApi.logEvent("exam_time_expired", {});
    setTimeout(() => router.push("/student/exams"), 3000);
  };

  const handleQuestionChange = async (index: number) => {
    if (submitPollRef.current) {
      clearInterval(submitPollRef.current);
      submitPollRef.current = null;
    }
    // Stop the current question's preview before navigating away
    try { await previewPaneRef.current?.stopAndReset(); } catch {}
    // Sync VS Code workspace files if active
    if (vscodeWorkspaceRef.current) {
      try {
        const latest = await vscodeWorkspaceRef.current.syncFiles();
        if (latest && Object.keys(latest).length > 0 && question) {
          setMultiFiles((prev: Record<number, Record<string, string>>) => ({
            ...prev,
            [question.id]: { ...(prev[question.id] || {}), ...latest },
          }));
        }
      } catch {}
    }
    // Collapse preview pane when switching questions
    setPreviewWidth(0);
    await triggerAutosave(); // Save coding draft before switching
    setCurrentQ(index);
    setRunOutput(null);
    setSubmitResult(null);
    setSubmissionStatus("idle");
    setSubmitError(null);
    setSubmitLoading(false);
    if (exam) {
      const nextQ = exam.questions[index];
      const qType = nextQ.question_type;
      if (!qType || ["coding", "sql", "django"].includes(qType)) {
        await loadDraft(nextQ.id, exam.allowed_languages[0]);
      }
      // Always load universal draft (handles both coding and non-coding gracefully)
      await loadUniversalDraft(nextQ.id);
    }
  };

  const handleLanguageChange = (lang: string) => {
    setLanguage(lang);
    if (question && !code[question.id]?.[lang]) {
      const starter = getStarterCode(question, lang);
      setCode(prev => ({
        ...prev,
        [question.id]: { ...(prev[question.id] || {}), [lang]: starter },
      }));
    }
  };

  const isMultiFile = isMultiFileQuestion(question);
  const currentProjectFiles = question ? (multiFiles[question.id] || getStarterFiles(question)) : {};
  const currentActiveFile = question
    ? (activeFilePath[question.id] || Object.keys(currentProjectFiles).find(p => !question.type_config?.starter_files?.find((sf: any) => sf.path === p)?.is_protected) || Object.keys(currentProjectFiles)[0] || "")
    : "";
  const isCurrentFileProtected = Boolean(
    question?.type_config?.starter_files?.find((sf: any) => sf.path === currentActiveFile)?.is_protected
  );
  const activeFileLanguage = getMonacoLanguageForPath(currentActiveFile);
  const currentCode = question
    ? (code[question.id]?.[language] ?? getStarterCode(question, language))
    : "";

  const handleCodeChange = (value: string | undefined) => {
    if (!question) return;
    if (isMultiFile) {
      if (isCurrentFileProtected) return;
      const updatedFiles = {
        ...(multiFiles[question.id] || getStarterFiles(question)),
        [currentActiveFile]: value || "",
      };
      setMultiFiles(prev => ({
        ...prev,
        [question.id]: updatedFiles,
      }));
      setUniversalAnswers(prev => ({
        ...prev,
        [question.id]: { ...(prev[question.id] || {}), files: updatedFiles },
      }));
    } else {
      setCode(prev => ({
        ...prev,
        [question.id]: { ...(prev[question.id] || {}), [language]: value || "" },
      }));
    }
  };

  const handleRun = async () => {
    if (!question) return;
    setRunLoading(true);
    setOutputTab("output");
    if (isOutputCollapsed) {
      setIsOutputCollapsed(false);
      setOutputPaneHeight(prevOutputHeightRef.current || 208);
    }

    let filesToRun = currentProjectFiles;
    if (isMultiFile && multiFileEditorMode === "vscode" && vscodeWorkspaceRef.current) {
      try {
        const latest = await vscodeWorkspaceRef.current.syncFiles();
        if (latest && Object.keys(latest).length > 0) {
          filesToRun = latest;
          setMultiFiles((prev: Record<number, Record<string, string>>) => ({
            ...prev,
            [question.id]: { ...(prev[question.id] || {}), ...latest },
          }));
        }
      } catch {}
    }

    try {
      const res = await submissionsApi.run(
        isMultiFile
          ? {
              question_id: question.id,
              language: "python",
              files: filesToRun,
              stdin,
            }
          : {
              question_id: question.id,
              language,
              code: currentCode,
              stdin,
            }
      );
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
    const confirmPrompt = isMultiFile
      ? `Submit your multi-file project for "${question.title}"?`
      : `Submit your ${language} solution for "${question.title}"?`;
    // Fix 1: Use ConfirmModal instead of window.confirm() to avoid triggering blur violation
    setConfirmModal({
      title: "Submit Solution",
      message: confirmPrompt + "\n\nYou can re-submit before the exam ends.",
      confirmLabel: "Submit",
      variant: "neutral",
      onConfirm: async () => {
        if (submitPollRef.current) {
          clearInterval(submitPollRef.current);
          submitPollRef.current = null;
        }

        setSubmitLoading(true);
        setSubmissionStatus("pending");
        setSubmitError(null);
        setOutputTab("verdict");
        if (isOutputCollapsed) {
          setIsOutputCollapsed(false);
          setOutputPaneHeight(prevOutputHeightRef.current || 208);
        }

        let filesToSubmit = currentProjectFiles;
        if (isMultiFile && multiFileEditorMode === "vscode" && vscodeWorkspaceRef.current) {
          try {
            const latest = await vscodeWorkspaceRef.current.syncFiles();
            if (latest && Object.keys(latest).length > 0) {
              filesToSubmit = latest;
              setMultiFiles((prev: Record<number, Record<string, string>>) => ({
                ...prev,
                [question.id]: { ...(prev[question.id] || {}), ...latest },
              }));
            }
          } catch {}
        }

        triggerAutosave();

        try {
          const res = await submissionsApi.submit(
            isMultiFile
              ? {
                  question_id: question.id,
                  language: "python",
                  files: filesToSubmit,
                }
              : {
                  question_id: question.id,
                  language,
                  code: currentCode,
                }
          );
          const subId = res.data.data.submission_id;
          toast.success("Submitted! Judging...");

          // Poll for verdict
          let attempts = 0;
          submitPollRef.current = setInterval(async () => {
            attempts++;
            try {
              const statusRes = await submissionsApi.status(subId);
              const data = statusRes.data.data;

              if (data.verdict === "pending") {
                setSubmissionStatus("pending");
                setSubmitResult(data);
              } else if (data.verdict === "running") {
                setSubmissionStatus("running");
                setSubmitResult(data);
              } else {
                // Terminal verdict reached
                if (submitPollRef.current) {
                  clearInterval(submitPollRef.current);
                  submitPollRef.current = null;
                }
                setSubmissionStatus("completed");
                setSubmitResult(data);
                setSubmitLoading(false);

                if (data.total_test_cases) {
                  setKnownTotalTestCases(prev => ({
                    ...prev,
                    [question.id]: data.total_test_cases,
                  }));
                }

                if (data.verdict === "accepted") {
                  toast.success("✅ Accepted! Great job!", { duration: 4000 });
                } else if (data.verdict === "compilation_error") {
                  toast.error("Compilation Error", { duration: 3000 });
                } else {
                  toast.error(`${data.verdict.replace(/_/g, " ")}`, { duration: 3000 });
                }
              }
            } catch (err: any) {
              if (submitPollRef.current) {
                clearInterval(submitPollRef.current);
                submitPollRef.current = null;
              }
              setSubmissionStatus("error");
              setSubmitError("Failed to fetch submission status from judge.");
              setSubmitLoading(false);
            }

            if (attempts > 100) {
              if (submitPollRef.current) {
                clearInterval(submitPollRef.current);
                submitPollRef.current = null;
              }
              setSubmissionStatus("error");
              setSubmitError("Submission judging timed out after 60 seconds.");
              setSubmitLoading(false);
            }
          }, 600);
        } catch (err: any) {
          const msg = err?.response?.data?.errors?.detail || "Submission failed.";
          toast.error(msg);
          setSubmissionStatus("error");
          setSubmitError(msg);
          setSubmitLoading(false);
        }
      },
    });
  };

  const handleCompleteExam = async () => {
    // Fix 1: Use ConfirmModal instead of window.confirm() to avoid triggering blur violation
    setConfirmModal({
      title: "End & Submit Exam",
      message: "Are you sure you want to end and submit the exam?\n\nThis action is final and cannot be undone.",
      confirmLabel: "End Exam",
      variant: "danger",
      onConfirm: async () => {
        // Stop any active preview or vscode workspace before ending the exam
        try { await previewPaneRef.current?.stopAndReset(); } catch {}
        try { await vscodeWorkspaceRef.current?.stop(); } catch {}
        await triggerAutosave();
        await sessionsApi.complete();
        toast.success("Exam submitted successfully!");
        router.push("/student/exams");
      },
    });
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

  // ─── Protected Exam Browser-Block Screen (P5) ────────────────────────────────
  if (clientRequired) {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center bg-[#0a0e1a] text-slate-100 p-6">
        <div className="max-w-md w-full rounded-3xl border border-violet-500/30 bg-[#0f172a] p-8 shadow-2xl space-y-6 text-center">
          <div className="w-16 h-16 rounded-3xl bg-violet-500/15 border border-violet-500/30 flex items-center justify-center text-violet-400 mx-auto">
            <Lock className="w-8 h-8" />
          </div>
          <div className="space-y-2">
            <h1 className="text-2xl font-bold tracking-tight text-white">
              Institutional Exam Client Required
            </h1>
            <p className="text-xs text-slate-400 leading-relaxed">
              This examination is protected and cannot be taken directly inside a standard web browser. 
              You must launch the exam via the official Institutional Exam Client.
            </p>
          </div>

          <div className="p-4 rounded-2xl bg-slate-900/60 border border-slate-800 text-xs text-left text-slate-400 space-y-2">
            <p className="font-semibold text-slate-200 flex items-center gap-1.5">
              <Shield className="w-4 h-4 text-violet-400" /> Secure Lockdown Environment
            </p>
            <p>
              The exam client provides full fullscreen lockdown, process security, and native assessment mode.
            </p>
          </div>

          <div className="space-y-3 pt-2">
            <button
              onClick={handleLaunchFromBrowserLock}
              disabled={launchingApp}
              id="browser-block-launch-client-btn"
              className="w-full px-5 py-3 rounded-2xl bg-gradient-to-r from-violet-600 to-indigo-600 hover:from-violet-500 hover:to-indigo-500 text-white font-bold text-xs shadow-lg shadow-violet-950/30 flex items-center justify-center gap-2 cursor-pointer disabled:opacity-70 transition-all"
            >
              {launchingApp ? (
                <>
                  <RefreshCw className="w-4 h-4 animate-spin" />
                  <span>Requesting Launch Ticket...</span>
                </>
              ) : (
                <>
                  <Play className="w-4 h-4 fill-white" />
                  <span>Launch in Institutional Exam Client</span>
                </>
              )}
            </button>

            <Link
              href="/student/download-client"
              id="browser-block-download-client-btn"
              className="w-full px-5 py-3 rounded-2xl bg-slate-800 hover:bg-slate-700 text-slate-200 font-semibold text-xs border border-slate-700 flex items-center justify-center gap-2 transition-colors block text-center"
            >
              <Download className="w-4 h-4" />
              <span>Download Exam Client (.dmg)</span>
            </Link>

            <Link
              href="/student/exams"
              className="text-xs text-slate-400 hover:text-white inline-block pt-1"
            >
              &larr; Return to Assigned Examinations
            </Link>
          </div>
        </div>
      </div>
    );
  }

  // ─── Pre-Exam Waiting Lobby (Early Login Window) ──────────────────────────
  if (exam && (secondsUntilStart > 0 || !question || !exam.questions || exam.questions.length === 0)) {
    const mins = Math.floor(secondsUntilStart / 60);
    const secs = secondsUntilStart % 60;
    const startFormatted = exam.scheduled_start
      ? new Date(exam.scheduled_start).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
      : "";

    return (
      <div className="min-h-screen flex flex-col bg-[#0a0e1a] text-slate-100">
        <header className="h-14 border-b border-[#1e2d47] bg-[#0c1322]/80 backdrop-blur flex items-center justify-between px-6 sticky top-0 z-50">
          <div className="flex items-center gap-3">
            <img
              src="/Rishihood_University_idxo_lfgcw_2.png"
              alt="RU Logo"
              className="h-7 w-7 object-contain shrink-0"
            />
            <div>
              <span className="text-sm font-bold text-slate-100 block">{exam.title}</span>
              <span className="text-[10px] text-blue-400 font-semibold block uppercase tracking-wider">
                Pre-Exam Check-in & Waiting Lobby
              </span>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/20 text-emerald-400 text-xs font-semibold">
              <CheckCircle className="w-3.5 h-3.5" /> Checked In & Verified
            </span>
          </div>
        </header>

        <main className="flex-1 max-w-4xl w-full mx-auto p-6 md:p-10 flex flex-col items-center justify-center">
          {/* Countdown Card */}
          <div className="w-full glass rounded-3xl p-8 border border-blue-500/30 bg-blue-950/20 text-center shadow-2xl relative overflow-hidden mb-6">
            <div className="absolute top-0 right-0 left-0 h-1 bg-gradient-to-r from-blue-500 via-indigo-500 to-emerald-500" />
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-blue-500/10 border border-blue-500/20 text-blue-400 text-xs font-semibold uppercase tracking-wider mb-4">
              <Clock className="w-3.5 h-3.5 animate-spin" /> Examination Starts At {startFormatted}
            </span>
            <h2 className="text-3xl sm:text-4xl font-black text-slate-100 tracking-tight mb-2">
              Examination Lobby Active
            </h2>
            <p className="text-xs sm:text-sm text-slate-400 max-w-lg mx-auto mb-6">
              You have successfully logged in early. Complete your environment checks below. Examination questions and coding workspace will unlock automatically when the timer reaches zero.
            </p>

            <div className="inline-flex items-center justify-center gap-3 bg-[#0a0f1d] border border-blue-500/40 rounded-2xl px-8 py-4 shadow-inner">
              <div className="text-center">
                <span className="block text-4xl sm:text-5xl font-mono font-black text-blue-400">
                  {String(mins).padStart(2, "0")}
                </span>
                <span className="text-[10px] uppercase font-bold text-slate-500 tracking-widest">Minutes</span>
              </div>
              <span className="text-4xl sm:text-5xl font-mono font-bold text-blue-400/60 pb-4">:</span>
              <div className="text-center">
                <span className="block text-4xl sm:text-5xl font-mono font-black text-blue-400">
                  {String(secs).padStart(2, "0")}
                </span>
                <span className="text-[10px] uppercase font-bold text-slate-500 tracking-widest">Seconds</span>
              </div>
            </div>
          </div>

          {/* System Readiness Checklist & Rules Grid */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5 w-full">
            {/* Environment Readiness Card */}
            <div className="glass rounded-2xl p-6 border border-[#1e2d47] space-y-4">
              <div className="flex items-center gap-2 border-b border-[#1e2d47] pb-3">
                <Shield className="w-4 h-4 text-emerald-400" />
                <h3 className="text-sm font-semibold text-slate-100">Environment Verification</h3>
              </div>
              <div className="space-y-3 text-xs">
                <div className="flex items-center justify-between p-3 rounded-xl bg-[#0c1322] border border-[#1e2d47]">
                  <span className="text-slate-300">Identity Authentication</span>
                  <span className="text-emerald-400 font-semibold flex items-center gap-1">
                    <CheckCircle className="w-3.5 h-3.5" /> Verified ({user?.full_name || user?.email})
                  </span>
                </div>
                <div className="flex items-center justify-between p-3 rounded-xl bg-[#0c1322] border border-[#1e2d47]">
                  <span className="text-slate-300">Active Exam Session</span>
                  <span className="text-emerald-400 font-semibold flex items-center gap-1">
                    <CheckCircle className="w-3.5 h-3.5" /> Connected (Session #{session?.id})
                  </span>
                </div>
                <div className="flex items-center justify-between p-3 rounded-xl bg-[#0c1322] border border-[#1e2d47]">
                  <span className="text-slate-300">Anti-Cheat Monitor</span>
                  <span className="text-emerald-400 font-semibold flex items-center gap-1">
                    <CheckCircle className="w-3.5 h-3.5" /> Armed (Max Strikes: {maxViolations})
                  </span>
                </div>
                <div className="flex items-center justify-between p-3 rounded-xl bg-[#0c1322] border border-[#1e2d47]">
                  <span className="text-slate-300">Fullscreen Assessment Mode</span>
                  {isFullscreen ? (
                    <span className="text-emerald-400 font-semibold flex items-center gap-1">
                      <CheckCircle className="w-3.5 h-3.5" /> Engaged
                    </span>
                  ) : (
                    <button
                      onClick={enterFullscreen}
                      className="px-2.5 py-1 rounded-lg bg-blue-600 hover:bg-blue-500 text-white font-semibold text-[11px] transition-colors"
                    >
                      Enter Fullscreen
                    </button>
                  )}
                </div>
              </div>
            </div>

            {/* Candidate Instructions */}
            <div className="glass rounded-2xl p-6 border border-[#1e2d47] space-y-3 flex flex-col justify-between">
              <div>
                <div className="flex items-center gap-2 border-b border-[#1e2d47] pb-3 mb-3">
                  <BookOpen className="w-4 h-4 text-blue-400" />
                  <h3 className="text-sm font-semibold text-slate-100">Instructions for Candidates</h3>
                </div>
                <div className="text-xs text-slate-300 whitespace-pre-wrap leading-relaxed max-h-48 overflow-y-auto pr-1">
                  {exam.instructions || "1. Read all question statements and sample I/O carefully.\n2. You can compile and test with custom input.\n3. Autosave is continuously active.\n4. Tab switches, exiting fullscreen, and dev tools shortcuts are monitored."}
                </div>
              </div>

              <div className="pt-3 border-t border-[#1e2d47] text-[11px] text-slate-400 flex items-center justify-between">
                <span>Duration Once Started:</span>
                <span className="font-semibold text-emerald-400">
                  {Math.round(exam.duration_seconds / 60)} minutes
                </span>
              </div>
            </div>
          </div>
        </main>
      </div>
    );
  }

  if (!exam || !question) return null;

  const isCodingQuestion = !question.question_type || ["coding", "sql", "django"].includes(question.question_type);
  const rawLangs = question.question_type === "sql"
    ? ["sql"]
    : question.question_type === "django"
    ? ["django"]
    : question.allowed_languages || exam.allowed_languages || ["python"];
  const langs = Array.isArray(rawLangs) && rawLangs.length > 0 ? rawLangs : ["python"];
  const isDanger = secondsLeft < 300;

  return (
    <div className="dark h-screen max-h-screen flex flex-col bg-[#0a0e1a] text-slate-100 overflow-hidden">
      {/* ── Top Bar ─────────────────────────────────────────────────────────── */}
      <header className="h-14 border-b border-[#1e2d47] bg-[#0a0e1a]/95 backdrop-blur flex items-center px-4 gap-4 sticky top-0 z-50">
        {/* University logo + Exam title */}
        <div className="flex items-center gap-3 flex-1 min-w-0">
          <img
            src="/Rishihood_University_idxo_lfgcw_2.png"
            alt="RU Logo"
            className="h-7 w-7 object-contain shrink-0"
          />
          <div className="min-w-0">
            <span className="text-sm font-bold text-slate-100 truncate block">{exam.title}</span>
            <span className="text-[10px] text-red-500 font-semibold block uppercase tracking-wider">Candidate Workspace</span>
          </div>
        </div>

        {/* Timer */}
        <div className={`flex items-center gap-2 px-4 py-1.5 rounded-xl border font-mono text-sm font-bold
          ${isDanger
            ? "border-rose-500/50 bg-rose-900/20 text-rose-400 animate-pulse"
            : "border-[#1e2d47] bg-[#0f1629] text-slate-200"
          }`}>
          <Clock className="w-3.5 h-3.5" />
          {formatTime(secondsLeft)}
        </div>

        {/* Anti-Cheat Violations Badge */}
        <div
          className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl border text-xs font-semibold font-mono transition-all ${
            violations === 0
              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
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
          className="hidden sm:flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-[#1e2d47] bg-[#0f1629] hover:bg-[#151f38] text-xs font-medium text-slate-300 transition-colors cursor-pointer"
          title="Toggle Fullscreen"
        >
          <Maximize className="w-3.5 h-3.5 text-red-500" /> Fullscreen
        </button>

        {/* Save status */}
        <div className="text-xs flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-[#1e2d47] bg-[#0f1629]/60 font-medium">
          {saveStatus === "saving" && (
            <span className="flex items-center gap-1.5 text-slate-400">
              <Loader2 className="w-3 h-3 animate-spin text-red-500" /> Saving...
            </span>
          )}
          {saveStatus === "saved" && (
            <span className="flex items-center gap-1.5 text-emerald-400 font-semibold">
              <CheckCircle className="w-3 h-3" /> Saved ✓
            </span>
          )}
          {saveStatus === "unsaved" && (
            <span className="flex items-center gap-1.5 text-amber-400">
              <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse" /> Unsaved
            </span>
          )}
          {saveStatus === "error" && (
            <span className="flex items-center gap-1.5 text-rose-400 font-semibold animate-pulse">
              <AlertCircle className="w-3.5 h-3.5" /> Connection lost — retrying...
            </span>
          )}
        </div>

        {/* End exam */}
        <button
          onClick={handleCompleteExam}
          className="flex items-center gap-1.5 text-xs text-slate-400 hover:text-rose-400 border border-[#1e2d47] hover:border-rose-500/40 bg-[#0f1629] hover:bg-rose-950/30 px-3 py-1.5 rounded-xl transition-all cursor-pointer"
        >
          <LogOut className="w-3.5 h-3.5" /> End Exam
        </button>
      </header>

      <div className="flex flex-1 min-h-0">
        {/* ── Question Nav Sidebar ──────────────────────────────────────────── */}
        <aside className="w-14 border-r border-[#1e2d47] bg-[#0c1220] flex flex-col items-center py-4 gap-2">
          {exam.questions.map((q, i) => {
            const isCurrent = i === currentQ;
            const isAnswered = answeredQuestions.has(q.id) || !!universalSubmissions[q.id];
            return (
              <button
                key={q.id}
                onClick={() => handleQuestionChange(i)}
                title={isAnswered ? `Q${q.order} — Answered` : `Q${q.order} — Not answered yet`}
                className={`relative w-8 h-8 rounded-full text-xs font-semibold transition-all cursor-pointer flex items-center justify-center
                  ${
                    isCurrent
                      ? "bg-[#CC0033] text-white font-bold shadow-md"
                      : isAnswered
                      ? "bg-emerald-500/10 text-emerald-400 border border-emerald-500/30 hover:bg-emerald-500/20"
                      : "text-slate-500 hover:text-slate-300 hover:bg-[#151f38]/60"
                  }`}
              >
                {q.order}
                {/* Answered dot indicator */}
                {isAnswered && !isCurrent && (
                  <span className="absolute bottom-0.5 right-0.5 w-1.5 h-1.5 rounded-full bg-emerald-400" />
                )}
              </button>
            );
          })}
        </aside>

        {/* ── Main Content ──────────────────────────────────────────────────── */}
        <div className="flex flex-1 min-h-0 overflow-hidden">
          {/* Question Panel */}
          <div
            id="exam-question-panel"
            style={{ width: `${questionPaneWidth}px` }}
            className="shrink-0 border-r border-[#1e2d47] overflow-y-auto p-5 space-y-5"
          >
            <div>
              <div className="flex items-center gap-2 mb-3">
                <span className="text-xs text-slate-500 bg-[#0f1629] px-2 py-0.5 rounded-md border border-[#1e2d47]">
                  Q{question.order} · {question.marks} marks
                </span>
                {question.question_type && QUESTION_TYPE_TAGS[question.question_type] && (
                  <span className={`text-xs px-2 py-0.5 rounded-md border font-semibold ${QUESTION_TYPE_TAGS[question.question_type].color}`}>
                    {QUESTION_TYPE_TAGS[question.question_type].short}
                  </span>
                )}
                {isCodingQuestion && question.time_limit_ms && (
                  <span className="text-xs text-slate-600">
                    {question.time_limit_ms}ms · {question.memory_limit_mb}MB
                  </span>
                )}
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

            {/* Sample I/O — coding questions only */}
            {isCodingQuestion && (question.sample_input || question.sample_output) && (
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

          {/* Vertical Drag Handle between Question Panel and Workspace Panel */}
          <DragHandle
            id="question-workspace-drag-handle"
            onPointerDown={onQuestionDragDown}
            onPointerMove={onQuestionDragMove}
            onPointerUp={onQuestionDragUp}
          />

          {/* Answer Workspace Panel — routes by question type */}
          <div className="flex-1 flex flex-col min-h-0 min-w-0 overflow-hidden">
            {isCodingQuestion ? (
              <>
                {/* Editor toolbar */}
                <div className="h-12 border-b border-[#1e2d47] bg-[#0a0e1a] flex items-center px-4 gap-3 shrink-0">
                  {isMultiFile ? (
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="text-xs px-2.5 py-1 rounded-lg bg-blue-500/15 text-blue-400 border border-blue-500/30 font-semibold font-mono flex items-center gap-1.5 shrink-0">
                        <Folder className="w-3.5 h-3.5" /> Project
                      </span>
                      {/* Editor mode toggle */}
                      <div className="flex items-center bg-[#0f1629] p-0.5 rounded-lg border border-[#1e2d47] shrink-0">
                        <button
                          onClick={() => setMultiFileEditorMode("vscode")}
                          className={`px-2 py-0.5 rounded text-[11px] font-semibold flex items-center gap-1 transition-all cursor-pointer ${
                            multiFileEditorMode === "vscode"
                              ? "bg-blue-600 text-white shadow-xs"
                              : "text-slate-400 hover:text-slate-200"
                          }`}
                          title="Full VS Code IDE with file tree & integrated terminal"
                        >
                          <Code2 className="w-3 h-3" />
                          <span>VS Code</span>
                        </button>
                        <button
                          onClick={() => setMultiFileEditorMode("classic")}
                          className={`px-2 py-0.5 rounded text-[11px] font-semibold flex items-center gap-1 transition-all cursor-pointer ${
                            multiFileEditorMode === "classic"
                              ? "bg-[#1e2d47] text-white shadow-xs"
                              : "text-slate-400 hover:text-slate-200"
                          }`}
                          title="Classic Monaco editor view"
                        >
                          <FileText className="w-3 h-3" />
                          <span>Classic</span>
                        </button>
                      </div>
                      {multiFileEditorMode === "classic" && currentActiveFile && (
                        <span className="text-[11px] text-slate-400 font-mono truncate">
                          {currentActiveFile}
                        </span>
                      )}
                    </div>
                  ) : (
                    <div className="flex items-center gap-2">
                      <select
                        value={language}
                        onChange={e => handleLanguageChange(e.target.value)}
                        className="text-xs bg-[#0f1629] border border-[#1e2d47] text-slate-200 rounded-xl px-3 py-1.5 focus:outline-none focus:border-blue-500 font-mono cursor-pointer shadow-xs"
                      >
                        {langs.map(lang => (
                          <option key={lang} value={lang}>{CANONICAL_LANG_NAMES[lang] || lang}</option>
                        ))}
                      </select>
                      {question?.type_config?.starter_code && (
                        <span className="hidden sm:inline-flex items-center gap-1 text-[10px] bg-blue-500/15 text-blue-400 border border-blue-500/30 px-2 py-0.5 rounded-full font-mono">
                          Starter Code
                        </span>
                      )}
                    </div>
                  )}
                  <span className="flex-1" />
                  {/* Preview toggle — opens/closes the preview pane; Django multi-file classic mode only */}
                  {isMultiFile && multiFileEditorMode === "classic" && (
                    <button
                      id="preview-toggle-btn"
                      onClick={() => setPreviewWidth(w => w > 0 ? 0 : 420)}
                      title={previewWidth > 0 ? "Hide preview pane" : "Open preview pane"}
                      className={`flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-xl border transition-all cursor-pointer font-semibold ${
                        previewWidth > 0
                          ? "bg-violet-500/15 text-violet-300 border-violet-500/30 hover:bg-violet-500/20"
                          : "text-slate-400 hover:text-slate-200 border-[#1e2d47] hover:border-slate-600 bg-[#0f1629]"
                      }`}
                    >
                      <Monitor className="w-3.5 h-3.5" />
                      Preview
                    </button>
                  )}
                  <button
                    onClick={() => triggerAutosave()}
                    className="flex items-center gap-1.5 text-xs text-slate-400 hover:text-slate-200 border border-[#1e2d47] bg-[#0f1629] hover:bg-[#151f38] px-3 py-1.5 rounded-xl transition-colors cursor-pointer"
                  >
                    <Save className="w-3.5 h-3.5" /> Save
                  </button>
                  <button
                    onClick={handleRun}
                    disabled={runLoading || submitLoading || (secondsLeft !== null && secondsLeft <= 0)}
                    className="flex items-center gap-1.5 text-xs bg-[#0f1629] hover:bg-[#151f38] border border-emerald-500/40 hover:border-emerald-500/70 text-emerald-400 px-3.5 py-1.5 rounded-xl transition-all font-semibold disabled:opacity-50 cursor-pointer shadow-xs disabled:cursor-not-allowed"
                    title={secondsLeft !== null && secondsLeft <= 0 ? "Session expired" : "Run code against custom input"}
                  >
                    {runLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
                    Run
                  </button>
                  <button
                    onClick={handleSubmit}
                    disabled={submitLoading || runLoading || (secondsLeft !== null && secondsLeft <= 0)}
                    className="flex items-center gap-1.5 text-xs bg-[#CC0033] hover:bg-[#a8002a] text-white px-4 py-1.5 rounded-xl transition-all font-semibold disabled:opacity-50 shadow-md cursor-pointer disabled:cursor-not-allowed"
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

                {/* Monaco Editor / Multi-file Workspace */}
                {isMultiFile ? (
                  multiFileEditorMode === "vscode" ? (
                    <div className="flex-1 min-h-0 relative">
                      <VSCodeWorkspace
                        key={`vscode-${question.id}`}
                        ref={vscodeWorkspaceRef}
                        questionId={question.id}
                        initialFiles={currentProjectFiles}
                        onFilesUpdate={(files) => {
                          setMultiFiles((prev: Record<number, Record<string, string>>) => ({
                            ...prev,
                            [question.id]: { ...(prev[question.id] || {}), ...files },
                          }));
                        }}
                      />
                    </div>
                  ) : (
                    <ResizablePanes
                      leftWidth={treeWidth}
                      rightWidth={previewWidth}
                      onLeftResize={setTreeWidth}
                      onRightResize={setPreviewWidth}
                      leftMinWidth={160}
                      leftMaxWidth={360}
                      rightMinWidth={300}
                    >
                      {/* ── Pane 1: File Tree Explorer ─────────────────────── */}
                      <DjangoFileTree
                        projectFiles={currentProjectFiles}
                        starterFiles={question.type_config?.starter_files ?? []}
                        activeFile={currentActiveFile}
                        onSelectFile={(path) =>
                          setActiveFilePath((prev) => ({ ...prev, [question.id]: path }))
                        }
                      />

                      {/* ── Pane 2: Monaco Editor ──────────────────────────── */}
                      <div className="flex flex-col h-full min-h-0">
                        {/* File breadcrumb bar */}
                        <div className="h-8 bg-[#0a0e18] border-b border-[#1e2d47] px-3 flex items-center justify-between text-xs shrink-0">
                          <div className="flex items-center gap-2 truncate">
                            <span className="font-mono text-slate-300 font-semibold truncate">{currentActiveFile}</span>
                            {isCurrentFileProtected ? (
                              <span className="inline-flex items-center gap-1 text-[10px] bg-amber-500/15 text-amber-300 border border-amber-500/30 px-2 py-0.5 rounded-full font-sans font-medium">
                                <Lock className="w-3 h-3 text-amber-400" /> Read-Only
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1 text-[10px] bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 px-2 py-0.5 rounded-full font-sans font-medium">
                                ✏️ Editable
                              </span>
                            )}
                          </div>
                          <span className="text-[10px] text-slate-500 font-mono shrink-0">
                            {activeFileLanguage}
                          </span>
                        </div>

                        {/* Monaco */}
                        <div className="flex-1 min-h-0">
                          <MonacoEditor
                            height="100%"
                            language={activeFileLanguage}
                            value={currentProjectFiles[currentActiveFile] ?? ""}
                            onChange={handleCodeChange}
                            theme="vs-dark"
                            options={{
                              readOnly: isCurrentFileProtected,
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
                      </div>

                      {/* ── Pane 3: Live Django Preview (Stage 5) ─────────── */}
                      <DjangoPreviewPane
                        key={`preview-${question.id}`}
                        ref={previewPaneRef}
                        questionId={question.id}
                        projectFiles={currentProjectFiles}
                        onClose={() => setPreviewWidth(0)}
                      />
                    </ResizablePanes>
                  )
                ) : (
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
                )}

                {/* Horizontal Drag Handle between Editor and Input/Output Panel */}
                {!isOutputCollapsed && (
                  <RowDragHandle
                    id="editor-output-drag-handle"
                    onPointerDown={onOutputDragDown}
                    onPointerMove={onOutputDragMove}
                    onPointerUp={onOutputDragUp}
                  />
                )}

                {/* Input / Output Panel */}
                <div
                  id="exam-output-panel"
                  style={{ height: isOutputCollapsed ? "36px" : `${outputPaneHeight}px` }}
                  className="shrink-0 border-t border-[#1e2d47] flex flex-col transition-[height] duration-150 ease-out"
                >
                  <div className="flex items-center gap-1 border-b border-[#1e2d47] bg-[#0f1629] px-4 h-9 shrink-0">
                    <button
                      onClick={() => {
                        setOutputTab("output");
                        if (isOutputCollapsed) {
                          setIsOutputCollapsed(false);
                          setOutputPaneHeight(prevOutputHeightRef.current || 208);
                        }
                      }}
                      className={`text-xs px-3 py-2 border-b-2 transition-colors ${outputTab === "output"
                        ? "border-blue-500 text-blue-400"
                        : "border-transparent text-slate-500 hover:text-slate-300"
                      }`}
                    >
                      <Terminal className="w-3.5 h-3.5 inline mr-1" />Custom Input / Output
                    </button>
                    <button
                      onClick={() => {
                        setOutputTab("verdict");
                        if (isOutputCollapsed) {
                          setIsOutputCollapsed(false);
                          setOutputPaneHeight(prevOutputHeightRef.current || 208);
                        }
                      }}
                      className={`text-xs px-3 py-2 border-b-2 transition-colors ${outputTab === "verdict"
                        ? "border-blue-500 text-blue-400"
                        : "border-transparent text-slate-500 hover:text-slate-300"
                      }`}
                    >
                      <BookOpen className="w-3.5 h-3.5 inline mr-1" />Submit Verdict
                    </button>

                    <div className="ml-auto flex items-center pr-1">
                      <button
                        id="output-panel-collapse-btn"
                        type="button"
                        onClick={toggleOutputCollapse}
                        className="px-2 py-1 rounded text-slate-400 hover:text-slate-200 hover:bg-[#1e2d47]/60 transition-colors flex items-center gap-1 text-xs"
                        title={isOutputCollapsed ? "Expand Output Panel" : "Collapse Output Panel"}
                        aria-label={isOutputCollapsed ? "Expand Output Panel" : "Collapse Output Panel"}
                      >
                        <span className="text-[11px] text-slate-400 hidden sm:inline">
                          {isOutputCollapsed ? "Expand" : "Collapse"}
                        </span>
                        {isOutputCollapsed ? (
                          <ChevronUp className="w-3.5 h-3.5 text-slate-400" />
                        ) : (
                          <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
                        )}
                      </button>
                    </div>
                  </div>

                  {!isOutputCollapsed && (
                    <div className="flex-1 flex min-h-0 overflow-hidden">
                      {outputTab === "output" ? (
                        <>
                          <div
                            id="output-stdin-pane"
                            style={{ width: `${stdinPaneWidth}px` }}
                            className="shrink-0 flex flex-col min-w-0"
                          >
                            <p className="text-xs text-slate-600 px-3 py-1.5 border-b border-[#1e2d47]">stdin</p>
                            <textarea
                              value={stdin}
                              onChange={e => setStdin(e.target.value)}
                              placeholder="Enter custom input..."
                              className="flex-1 bg-transparent text-xs text-slate-300 font-mono p-3 resize-none focus:outline-none placeholder-slate-700"
                            />
                          </div>

                          <DragHandle
                            id="stdin-stdout-drag-handle"
                            onPointerDown={onStdinDragDown}
                            onPointerMove={onStdinDragMove}
                            onPointerUp={onStdinDragUp}
                          />

                          <div
                            id="output-stdout-pane"
                            className="flex-1 flex flex-col overflow-auto min-w-0"
                          >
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
                          <SubmissionResultPanel
                            status={submissionStatus}
                            result={submitResult}
                            marks={question?.marks}
                            totalTestCasesHint={
                              question
                                ? (knownTotalTestCases[question.id] || question.sample_test_cases?.length || 0)
                                : 0
                            }
                            errorMessage={submitError}
                          />
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </>
            ) : (
              /* ─── Universal Objective / Subjective Answer Workspace ──────────────── */
              <div className="flex-1 overflow-y-auto">
                <UniversalStudentAnswerWorkspace
                  question={{
                    id: question.id,
                    order: question.order,
                    title: question.title,
                    statement: question.statement,
                    marks: question.marks,
                    negative_marks: question.negative_marks,
                    difficulty: question.difficulty,
                    question_type: question.question_type as QuestionType,
                    type_config: question.type_config,
                  }}
                  currentAnswer={universalAnswers[question.id]}
                  onAnswerChange={handleUniversalAnswerChange}
                  onSubmitAnswer={handleUniversalSubmitAnswer}
                  submitting={submittingObjective || (secondsLeft !== null && secondsLeft <= 0)}
                  saveStatus={saveStatus}
                  lastSubmission={universalSubmissions[question.id]}
                  onNextQuestion={currentQ < exam.questions.length - 1 ? () => handleQuestionChange(currentQ + 1) : undefined}
                  onPrevQuestion={currentQ > 0 ? () => handleQuestionChange(currentQ - 1) : undefined}
                  hasNextQuestion={currentQ < exam.questions.length - 1}
                  hasPrevQuestion={currentQ > 0}
                />
              </div>
            )}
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

      {/* Fix 1: In-exam confirmation modal — prevents window.confirm() blur violations */}
      <ConfirmModal state={confirmModal} onClose={() => setConfirmModal(null)} />
    </div>
  );
}
