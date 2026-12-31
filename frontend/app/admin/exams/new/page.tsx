"use client";

import { useState, useEffect, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { examsApi, papersApi } from "@/lib/api";
import toast from "react-hot-toast";
import { ArrowLeft, BookOpen, Clock, Calendar, Check, Save, ShieldAlert, FileText, CheckCircle2 } from "lucide-react";

const AVAILABLE_LANGUAGES = [
  { id: "python", label: "Python 3" },
  { id: "c", label: "C" },
  { id: "cpp", label: "C++17" },
  { id: "java", label: "Java 17" },
  { id: "javascript", label: "JavaScript" },
  { id: "go", label: "Go" },
  { id: "rust", label: "Rust" },
  { id: "csharp", label: "C#" },
  { id: "kotlin", label: "Kotlin" },
  { id: "typescript", label: "TypeScript" },
  { id: "r", label: "R" },
  { id: "php", label: "PHP" },
];

function NewExamContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [submitting, setSubmitting] = useState(false);

  // Question Papers state
  const [approvedPapers, setApprovedPapers] = useState<any[]>([]);
  const [selectedPaperId, setSelectedPaperId] = useState<number | null>(null);
  const [loadingPapers, setLoadingPapers] = useState(false);

  // Form state
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [instructions, setInstructions] = useState(
    "1. Read each question statement and input/output format carefully.\n2. You can run custom test cases using the Run button.\n3. Make sure to Submit before the timer expires.\n4. Switching tabs, leaving full-screen, or copy-pasting is strictly monitored."
  );
  const [scheduledStart, setScheduledStart] = useState("");
  const [scheduledEnd, setScheduledEnd] = useState("");
  const [durationMinutes, setDurationMinutes] = useState(60);
  const [allowedLanguages, setAllowedLanguages] = useState<string[]>([
    "python",
    "javascript",
    "cpp",
  ]);
  const [passingScore, setPassingScore] = useState(40);
  const [maxViolations, setMaxViolations] = useState(5);
  const [strikeLimitEnabled, setStrikeLimitEnabled] = useState(true);
  const [earlyLoginMinutes, setEarlyLoginMinutes] = useState(30);
  const [isPublished, setIsPublished] = useState(false);

  const applyPaper = (paper: any) => {
    setSelectedPaperId(paper.id);
    setTitle((prev) => (!prev || prev.includes("Examination") ? `${paper.title} Examination` : prev));
    setDescription((prev) => (!prev && paper.subject_name ? `Official examination for ${paper.subject_name} (${paper.subject_code || ""})` : prev));
  };

  useEffect(() => {
    async function loadApprovedPapers() {
      try {
        setLoadingPapers(true);
        const res = await papersApi.list({ status: "approved" });
        const list = res.data.data || res.data.results || (Array.isArray(res.data) ? res.data : []);
        const approved = list.filter((p: any) => p.status === "approved");
        setApprovedPapers(approved);

        const paramPaperId = searchParams.get("paperId");
        if (paramPaperId) {
          const matched = approved.find((p: any) => p.id === Number(paramPaperId));
          if (matched) {
            applyPaper(matched);
          } else {
            try {
              const detailRes = await papersApi.detail(Number(paramPaperId));
              const p = detailRes.data.data || detailRes.data;
              if (p) {
                setApprovedPapers((prev) => [p, ...prev]);
                applyPaper(p);
              }
            } catch {}
          }
        }
      } catch (err) {
        console.error("Failed to load approved question papers", err);
      } finally {
        setLoadingPapers(false);
      }
    }
    loadApprovedPapers();
  }, [searchParams]);

  const handlePaperChange = (idStr: string) => {
    if (!idStr || idStr === "0") {
      setSelectedPaperId(null);
      return;
    }
    const id = Number(idStr);
    const chosen = approvedPapers.find((p) => p.id === id);
    if (chosen) {
      applyPaper(chosen);
    }
  };

  const selectedPaper = approvedPapers.find((p) => p.id === selectedPaperId);

  const toggleLanguage = (langId: string) => {
    setAllowedLanguages((prev) =>
      prev.includes(langId)
        ? prev.filter((id) => id !== langId)
        : [...prev, langId]
    );
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) {
      toast.error("Please enter an exam title");
      return;
    }
    if (!scheduledStart || !scheduledEnd) {
      toast.error("Please specify both start and end time");
      return;
    }

    const startDate = new Date(scheduledStart);
    const endDate = new Date(scheduledEnd);

    if (endDate <= startDate) {
      toast.error("End time must be strictly after start time");
      return;
    }

    const durationSeconds = durationMinutes * 60;
    const windowSeconds = (endDate.getTime() - startDate.getTime()) / 1000;
    if (durationSeconds > windowSeconds) {
      toast.error("Exam duration cannot exceed the overall scheduled window");
      return;
    }

    if (allowedLanguages.length === 0) {
      toast.error("Select at least one allowed programming language");
      return;
    }

    try {
      setSubmitting(true);
      const payload: any = {
        title: title.trim(),
        description: description.trim(),
        instructions: instructions.trim(),
        scheduled_start: startDate.toISOString(),
        scheduled_end: endDate.toISOString(),
        duration_seconds: durationSeconds,
        allowed_languages: allowedLanguages,
        passing_score: passingScore,
        max_violations: strikeLimitEnabled ? maxViolations : 0,
        early_login_minutes: earlyLoginMinutes,
        is_published: selectedPaper ? isPublished : false,
      };

      if (selectedPaper) {
        payload.question_paper = selectedPaper.id;
        payload.question_paper_version = selectedPaper.version;
        if (selectedPaper.subject) {
          payload.subject = selectedPaper.subject;
        }
      }

      const res = await examsApi.create(payload);
      const newExam = res.data.data || res.data;
      if (selectedPaper) {
        toast.success("Exam created & populated from approved question paper!");
        router.push(`/admin/exams/${newExam.id}`);
      } else {
        toast.success("Exam created in Draft mode. Now add your questions!");
        router.push(`/admin/exams/${newExam.id}/questions/new`);
      }
    } catch (err: any) {
      const errorMsg =
        err.response?.data?.errors?.detail ||
        (typeof err.response?.data?.errors === "object"
          ? JSON.stringify(err.response.data.errors)
          : "Failed to create exam");
      toast.error(errorMsg);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="p-8 max-w-4xl mx-auto">
      {/* Back button */}
      <Link
        href="/admin/exams"
        className="inline-flex items-center gap-2 text-xs font-medium text-slate-400 hover:text-slate-200 transition-colors mb-6"
      >
        <ArrowLeft className="w-3.5 h-3.5" /> Back to Exams
      </Link>

      <div className="flex items-center justify-between mb-8">
        <div>
          <h1 className="text-2xl font-bold text-slate-100">Create New Exam</h1>
          <p className="text-slate-500 mt-1 text-sm">
            Set examination schedule, timing constraints, and language rules
          </p>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="space-y-6">
        {/* Source Question Paper Card */}
        <div className="glass rounded-2xl p-6 border border-blue-500/30 bg-blue-950/10 space-y-4">
          <div className="flex items-center justify-between border-b border-[#1e2d47] pb-3">
            <h2 className="text-sm font-semibold text-slate-200 flex items-center gap-2">
              <FileText className="w-4 h-4 text-blue-400" /> Source Question Paper
            </h2>
            <span className="text-[11px] px-2 py-0.5 rounded-full bg-blue-500/10 text-blue-400 border border-blue-500/20 font-medium">
              Academic Import
            </span>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1.5">
              Select Approved Question Paper (Optional)
            </label>
            <select
              value={selectedPaperId || 0}
              onChange={(e) => handlePaperChange(e.target.value)}
              className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
            >
              <option value={0}>-- None (Manual Questions) --</option>
              {approvedPapers.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.title} (v{p.version}) — {p.subject_code ? `${p.subject_code} ${p.subject_name}` : `Subject #${p.subject}`} ({p.total_marks} Marks)
                </option>
              ))}
            </select>
            <p className="text-[11px] text-slate-400 mt-1.5">
              Selecting an approved paper automatically imports all questions, hidden test cases, and academic scope.
            </p>
          </div>

          {selectedPaper && (
            <div className="p-3.5 rounded-xl bg-blue-500/10 border border-blue-500/20 text-xs space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-blue-300 flex items-center gap-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5 text-blue-400" />
                  {selectedPaper.title} <span className="font-mono text-[10px] px-1.5 py-0.2 bg-blue-500/20 rounded">v{selectedPaper.version}</span>
                </span>
                <span className="text-[11px] font-mono font-bold text-blue-400">
                  {selectedPaper.subject_code}
                </span>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-slate-400 text-[11px] pt-1 border-t border-blue-500/20">
                <div>Subject: <strong className="text-slate-200">{selectedPaper.subject_name || "Assigned"}</strong></div>
                <div>Scope: <strong className="text-slate-200">{selectedPaper.program_name || selectedPaper.department_name || "All Programs"}</strong></div>
                <div>Total Marks: <strong className="text-slate-200">{selectedPaper.total_marks}</strong></div>
              </div>
            </div>
          )}
        </div>

        {/* Basic Details */}
        <div className="glass rounded-2xl p-6 border border-[#1e2d47] space-y-4">
          <h2 className="text-sm font-semibold text-slate-200 border-b border-[#1e2d47] pb-3 flex items-center gap-2">
            <BookOpen className="w-4 h-4 text-blue-400" /> Exam Information
          </h2>

          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1.5">
              Exam Title <span className="text-red-400">*</span>
            </label>
            <input
              type="text"
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Data Structures & Algorithms Midterm 2026"
              className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 placeholder-slate-500 focus:outline-none focus:border-blue-500/50"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1.5">
              Description / Overview
            </label>
            <textarea
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Short description shown to students in their exam catalog..."
              className="w-full px-3.5 py-2 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 placeholder-slate-500 focus:outline-none focus:border-blue-500/50"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1.5">
              General Instructions
            </label>
            <textarea
              rows={4}
              value={instructions}
              onChange={(e) => setInstructions(e.target.value)}
              placeholder="Rules and instructions displayed to students upon entering the exam..."
              className="w-full px-3.5 py-2 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 placeholder-slate-500 focus:outline-none focus:border-blue-500/50"
            />
          </div>
        </div>

        {/* Schedule & Duration */}
        <div className="glass rounded-2xl p-6 border border-[#1e2d47] space-y-4">
          <h2 className="text-sm font-semibold text-slate-200 border-b border-[#1e2d47] pb-3 flex items-center gap-2">
            <Clock className="w-4 h-4 text-emerald-400" /> Schedule & Time Limit
          </h2>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1.5">
                Scheduled Window Start <span className="text-red-400">*</span>
              </label>
              <input
                type="datetime-local"
                required
                value={scheduledStart}
                onChange={(e) => setScheduledStart(e.target.value)}
                className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
              />
              <p className="text-[11px] text-slate-500 mt-1">Students cannot start before this time</p>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1.5">
                Scheduled Window End <span className="text-red-400">*</span>
              </label>
              <input
                type="datetime-local"
                required
                value={scheduledEnd}
                onChange={(e) => setScheduledEnd(e.target.value)}
                className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
              />
              <p className="text-[11px] text-slate-500 mt-1">Exam window closes strictly at this time</p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-2">
            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1.5">
                Candidate Duration (Minutes) <span className="text-red-400">*</span>
              </label>
              <input
                type="number"
                min={5}
                max={600}
                required
                value={durationMinutes}
                onChange={(e) => setDurationMinutes(parseInt(e.target.value) || 60)}
                className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
              />
              <p className="text-[11px] text-slate-500 mt-1">
                Individual countdown timer once student clicks "Start"
              </p>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1.5">
                Early Login Window (Minutes)
              </label>
              <input
                type="number"
                min={0}
                max={120}
                value={earlyLoginMinutes}
                onChange={(e) => setEarlyLoginMinutes(parseInt(e.target.value) || 0)}
                className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
              />
              <p className="text-[11px] text-slate-500 mt-1">Lobby opens 30m prior to start</p>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1.5">
                Passing Score (%)
              </label>
              <input
                type="number"
                min={0}
                max={100}
                value={passingScore}
                onChange={(e) => setPassingScore(parseInt(e.target.value) || 0)}
                className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
              />
              <p className="text-[11px] text-slate-500 mt-1">Benchmark percentage required to pass</p>
            </div>
          </div>
        </div>

        {/* Security & Anti-Cheat */}
        <div className="glass rounded-2xl p-6 border border-[#1e2d47] space-y-4">
          <h2 className="text-sm font-semibold text-slate-200 border-b border-[#1e2d47] pb-3 flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-amber-400" /> Security & Anti-Cheat Limits
          </h2>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label className="block text-xs font-semibold text-slate-300">
                  Strike Limit (Max Violations)
                </label>
                <button
                  type="button"
                  onClick={() => setStrikeLimitEnabled((prev) => !prev)}
                  className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${
                    strikeLimitEnabled ? "bg-blue-600" : "bg-slate-700"
                  }`}
                  role="switch"
                  aria-checked={strikeLimitEnabled}
                  aria-label="Enable strike limit"
                >
                  <span
                    className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform ${
                      strikeLimitEnabled ? "translate-x-4" : "translate-x-0"
                    }`}
                  />
                </button>
              </div>
              {strikeLimitEnabled ? (
                <>
                  <input
                    type="number"
                    min={1}
                    max={50}
                    value={maxViolations}
                    onChange={(e) => {
                      const v = parseInt(e.target.value, 10);
                      setMaxViolations(Number.isNaN(v) ? 5 : Math.max(1, Math.min(50, v)));
                    }}
                    className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
                  />
                  <p className="text-[11px] text-slate-500 mt-1">
                    Strikes trigger auto-submission and flag candidate.
                  </p>
                </>
              ) : (
                <p className="text-[11px] text-emerald-400 px-3 py-2.5 rounded-xl bg-emerald-950/30 border border-emerald-800/40">
                  No strike limit — students will not be auto-submitted for violations.
                </p>
              )}
            </div>
          </div>
        </div>

        {/* Language Permissions */}
        <div className="glass rounded-2xl p-6 border border-[#1e2d47] space-y-4">
          <div className="flex items-center justify-between border-b border-[#1e2d47] pb-3">
            <h2 className="text-sm font-semibold text-slate-200 flex items-center gap-2">
              <Calendar className="w-4 h-4 text-purple-400" /> Permitted Programming Languages
            </h2>
            <span className="text-xs text-slate-500">
              {allowedLanguages.length} selected
            </span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
            {AVAILABLE_LANGUAGES.map((lang) => {
              const active = allowedLanguages.includes(lang.id);
              return (
                <button
                  type="button"
                  key={lang.id}
                  onClick={() => toggleLanguage(lang.id)}
                  className={`flex items-center justify-between p-3 rounded-xl border text-xs font-medium transition-all text-left ${
                    active
                      ? "bg-blue-600/20 border-blue-500/50 text-blue-200 shadow-sm shadow-blue-900/20"
                      : "bg-[#0c1322] border-[#1e2d47] text-slate-400 hover:text-slate-300 hover:border-slate-700"
                  }`}
                >
                  <span>{lang.label}</span>
                  <div
                    className={`w-4 h-4 rounded-md flex items-center justify-center border transition-all ${
                      active
                        ? "bg-blue-600 border-blue-500 text-white"
                        : "border-slate-700"
                    }`}
                  >
                    {active && <Check className="w-3 h-3 stroke-[3]" />}
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        {/* Publish Status / Mode */}
        {selectedPaper ? (
          <div className="glass rounded-2xl p-5 border border-[#1e2d47] flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-slate-200">Publish Immediately</h3>
              <p className="text-xs text-slate-500 mt-0.5">
                If enabled, enrolled students will immediately see this exam in their portal.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setIsPublished(!isPublished)}
              className={`w-12 h-6 rounded-full transition-colors relative flex items-center px-0.5 ${
                isPublished ? "bg-blue-600" : "bg-slate-700"
              }`}
            >
              <div
                className={`w-5 h-5 rounded-full bg-white transition-transform ${
                  isPublished ? "translate-x-6" : "translate-x-0"
                }`}
              />
            </button>
          </div>
        ) : (
          <div className="glass rounded-2xl p-5 border border-[#1e2d47] flex items-center justify-between">
            <div>
              <div className="flex items-center gap-2">
                <h3 className="text-sm font-semibold text-slate-200">Publication Status: Draft</h3>
                <span className="text-[11px] px-2 py-0.5 rounded-full bg-amber-500/10 text-amber-400 border border-amber-500/20 font-medium">
                  Draft Mode
                </span>
              </div>
              <p className="text-xs text-slate-500 mt-1">
                This examination will be created as a Draft so you can add questions and assign cohorts before publishing to students.
              </p>
            </div>
          </div>
        )}

        {/* Submit Actions */}
        <div className="flex items-center justify-end gap-3 pt-2">
          <Link
            href="/admin/exams"
            className="px-5 py-2.5 rounded-xl text-sm font-medium text-slate-400 hover:text-slate-200 hover:bg-[#141c2e] transition-all"
          >
            Cancel
          </Link>
          <button
            type="submit"
            disabled={submitting}
            className="flex items-center gap-2 bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white text-sm font-medium px-6 py-2.5 rounded-xl transition-all shadow-lg shadow-blue-900/30 cursor-pointer"
          >
            <Save className="w-4 h-4" />
            {submitting
              ? "Creating Exam..."
              : selectedPaper
              ? "Schedule & Populate Exam →"
              : "Create & Add Questions →"}
          </button>
        </div>
      </form>
    </div>
  );
}

export default function NewExamPage() {
  return (
    <Suspense fallback={
      <div className="p-8 max-w-4xl mx-auto space-y-4">
        <div className="h-8 w-48 rounded-xl skeleton" />
        <div className="h-64 rounded-2xl skeleton" />
      </div>
    }>
      <NewExamContent />
    </Suspense>
  );
}
