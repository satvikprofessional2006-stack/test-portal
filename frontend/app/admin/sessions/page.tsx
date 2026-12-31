"use client";

import { useEffect, useState, useRef, useMemo } from "react";
import Link from "next/link";
import { sessionsApi } from "@/lib/api";
import toast from "react-hot-toast";
import {
  Activity, ShieldAlert, RefreshCw, AlertTriangle,
  StopCircle, CheckCircle, Wifi, WifiOff, Search, PlusCircle, RotateCcw,
  Play, FileCode, CheckCircle2, X, BookOpen, ChevronLeft,
  Users, Clock, Zap,
} from "lucide-react";

interface ActiveSession {
  session_id: number;
  student_name: string;
  student_email: string;
  exam_title: string;
  exam_id: number;
  started_at: string;
  completed_at?: string | null;
  seconds_remaining: number;
  ip_address: string;
  last_heartbeat_at: string;
  violation_count?: number;
  max_violations?: number;
  is_flagged?: boolean;
  flag_reason?: string;
  status?: string;
  lockdown_status?: string;
  current_question_order?: number;
  drafts_count?: number;
  submissions_count?: number;
}

interface StatusCounts {
  active: number;
  submitted: number;
  terminated: number;
  all: number;
}

interface ExamCard {
  exam_id: number;
  exam_title: string;
  active: number;
  submitted: number;
  terminated: number;
  flagged: number;
  total: number;
}

export default function AdminLiveSessionsPage() {
  const [allSessions, setAllSessions] = useState<ActiveSession[]>([]);
  const [counts, setCounts] = useState<StatusCounts>({ active: 0, submitted: 0, terminated: 0, all: 0 });
  const [loading, setLoading] = useState(true);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const timerRef = useRef<NodeJS.Timeout | null>(null);

  // Drill-in state
  const [selectedExam, setSelectedExam] = useState<ExamCard | null>(null);
  const [statusTab, setStatusTab] = useState<"active" | "submitted" | "terminated" | "all">("active");
  const [search, setSearch] = useState("");
  const [examSearch, setExamSearch] = useState("");

  // Reopen Modal
  const [reopenModalSession, setReopenModalSession] = useState<ActiveSession | null>(null);
  const [reopenExtraMinutes, setReopenExtraMinutes] = useState(15);
  const [reopenReason, setReopenReason] = useState("Accidental submission / technical glitch resolved");
  const [reopenResetViolations, setReopenResetViolations] = useState(true);
  const [reopening, setReopening] = useState(false);
  const [terminatingId, setTerminatingId] = useState<number | null>(null);

  const fetchSessions = async (showLoading = false) => {
    if (showLoading) setLoading(true);
    try {
      // Fetch all statuses so exam cards show full picture
      const res = await sessionsApi.activeSessions({ status: "all" });
      const list: ActiveSession[] = res.data.data || [];
      setAllSessions(list);
      if (res.data.counts) setCounts(res.data.counts);
    } catch (err: any) {
      toast.error(err.response?.data?.errors?.detail || "Failed to load sessions");
    } finally {
      if (showLoading) setLoading(false);
    }
  };

  useEffect(() => {
    fetchSessions(true);
    if (autoRefresh) {
      timerRef.current = setInterval(() => fetchSessions(false), 5000);
    }
    return () => { if (timerRef.current) clearInterval(timerRef.current); };
  }, [autoRefresh]);

  // Build exam cards from all sessions
  const examCards = useMemo<ExamCard[]>(() => {
    const map = new Map<number, ExamCard>();
    allSessions.forEach((s) => {
      if (!map.has(s.exam_id)) {
        map.set(s.exam_id, { exam_id: s.exam_id, exam_title: s.exam_title, active: 0, submitted: 0, terminated: 0, flagged: 0, total: 0 });
      }
      const card = map.get(s.exam_id)!;
      card.total++;
      if (["submitted", "completed", "auto_submitted"].includes(s.status || "")) card.submitted++;
      else if (["terminated", "timed_out"].includes(s.status || "")) card.terminated++;
      else if (s.status === "active") card.active++;
      if (s.is_flagged) card.flagged++;
    });
    return Array.from(map.values()).sort((a, b) => b.active - a.active);
  }, [allSessions]);

  // Sessions in the selected exam, filtered by status tab + search
  const drillSessions = useMemo(() => {
    if (!selectedExam) return [];
    return allSessions.filter((s) => {
      if (s.exam_id !== selectedExam.exam_id) return false;
      if (statusTab !== "all") {
        const activeSet = new Set(["active"]);
        const submittedSet = new Set(["submitted", "completed", "auto_submitted"]);
        const terminatedSet = new Set(["terminated", "timed_out"]);
        if (statusTab === "active" && !activeSet.has(s.status || "")) return false;
        if (statusTab === "submitted" && !submittedSet.has(s.status || "")) return false;
        if (statusTab === "terminated" && !terminatedSet.has(s.status || "")) return false;
      }
      const q = search.toLowerCase();
      return (
        s.student_name.toLowerCase().includes(q) ||
        s.student_email.toLowerCase().includes(q)
      );
    });
  }, [allSessions, selectedExam, statusTab, search]);

  // Drill-in counts for tabs
  const drillCounts = useMemo(() => {
    if (!selectedExam) return { active: 0, submitted: 0, terminated: 0, all: 0 };
    const examSessions = allSessions.filter((s) => s.exam_id === selectedExam.exam_id);
    return {
      active: examSessions.filter((s) => s.status === "active").length,
      submitted: examSessions.filter((s) => ["submitted", "completed", "auto_submitted"].includes(s.status || "")).length,
      terminated: examSessions.filter((s) => ["terminated", "timed_out"].includes(s.status || "")).length,
      all: examSessions.length,
    };
  }, [allSessions, selectedExam]);

  // Actions
  const handleTerminate = async (sessionId: number, studentName: string) => {
    if (!window.confirm(`Forcibly terminate ${studentName}'s session?`)) return;
    try {
      setTerminatingId(sessionId);
      await sessionsApi.terminate(sessionId);
      toast.success(`Session for ${studentName} terminated.`);
      fetchSessions(false);
    } catch (err: any) {
      toast.error(err.response?.data?.errors?.detail || "Failed to terminate session");
    } finally { setTerminatingId(null); }
  };

  const handleExtend = async (sessionId: number, studentName: string) => {
    try {
      await sessionsApi.extend(sessionId, 15);
      toast.success(`Added 15 minutes to ${studentName}'s session.`);
      fetchSessions(false);
    } catch (err: any) {
      toast.error(err.response?.data?.errors?.detail || "Failed to extend");
    }
  };

  const handleReset = async (sessionId: number, studentName: string) => {
    if (!window.confirm(`Reset session for ${studentName}?`)) return;
    try {
      await sessionsApi.reset(sessionId);
      toast.success(`Session reset for ${studentName}.`);
      fetchSessions(false);
    } catch (err: any) {
      toast.error(err.response?.data?.errors?.detail || "Failed to reset");
    }
  };

  const openReopenModal = (session: ActiveSession) => {
    setReopenModalSession(session);
    setReopenExtraMinutes(15);
    setReopenReason("Accidental submission / technical glitch resolved");
    setReopenResetViolations(true);
  };

  const handleConfirmReopen = async () => {
    if (!reopenModalSession) return;
    try {
      setReopening(true);
      await sessionsApi.reopen(reopenModalSession.session_id, {
        extra_minutes: reopenExtraMinutes,
        reason: reopenReason,
        reset_violations: reopenResetViolations,
      });
      toast.success(`Session re-opened for ${reopenModalSession.student_name}.`);
      setReopenModalSession(null);
      fetchSessions(false);
    } catch (err: any) {
      toast.error(err.response?.data?.errors?.detail || "Failed to re-open");
    } finally { setReopening(false); }
  };

  const getHeartbeatStatus = (ts: string) => {
    const diff = Math.floor((Date.now() - new Date(ts).getTime()) / 1000);
    if (diff < 45) return { label: "Online", icon: Wifi, cls: "text-emerald-400" };
    if (diff < 120) return { label: "Lagging", icon: AlertTriangle, cls: "text-amber-400" };
    return { label: "Offline", icon: WifiOff, cls: "text-red-400" };
  };

  const formatRemaining = (seconds: number) => {
    if (seconds <= 0) return "00:00";
    const m = Math.floor(seconds / 60), s = seconds % 60;
    if (m < 60) return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    return `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`;
  };

  const statusLabel = (s?: string) =>
    ({ active: "Active", submitted: "Submitted", completed: "Completed", auto_submitted: "Auto-Submitted", terminated: "Terminated", timed_out: "Timed Out" }[s ?? ""] ?? s ?? "—");

  const isInactive = (s?: string) => ["submitted", "completed", "auto_submitted", "terminated", "timed_out"].includes(s ?? "");
  const isSubmitted = (s?: string) => ["submitted", "completed", "auto_submitted"].includes(s ?? "");

  // ─────────────────────────────────────────────
  // VIEW: Exam card list
  // ─────────────────────────────────────────────
  const ExamListView = () => (
    <div className="p-8 max-w-5xl mx-auto">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-8">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-bold text-slate-100">Live Sessions</h1>
            <span className="flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-emerald-950/40 text-emerald-400 border border-emerald-800/40 animate-pulse">
              <span className="w-2 h-2 rounded-full bg-emerald-400" /> Proctor Console
            </span>
          </div>
          <p className="text-slate-500 mt-1 text-sm">Select an exam to view and manage its candidate sessions</p>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={() => setAutoRefresh(!autoRefresh)}
            className={`flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-medium border transition-all ${
              autoRefresh ? "bg-blue-600/20 text-blue-400 border-blue-500/30" : "bg-[#131c2e] text-slate-400 border-[#1e2d47]"
            }`}
          >
            <RefreshCw className={`w-3.5 h-3.5 ${autoRefresh ? "animate-spin" : ""}`} />
            {autoRefresh ? "Auto (5s)" : "Paused"}
          </button>
          <button onClick={() => fetchSessions(true)} className="p-2 text-slate-400 hover:text-slate-200 bg-[#131c2e] border border-[#1e2d47] rounded-xl hover:bg-[#1a273f] transition-all cursor-pointer" title="Refresh">
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Global stat pills */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-8">
        {[
          { label: "Active", value: counts.active, color: "text-emerald-400", bg: "bg-emerald-950/30 border-emerald-800/30", dot: true },
          { label: "Submitted", value: counts.submitted, color: "text-blue-400", bg: "bg-blue-950/30 border-blue-800/30" },
          { label: "Terminated", value: counts.terminated, color: "text-red-400", bg: "bg-red-950/30 border-red-800/30" },
          { label: "Total", value: counts.all, color: "text-slate-300", bg: "bg-[#131c2e] border-[#1e2d47]" },
        ].map((s) => (
          <div key={s.label} className={`glass rounded-2xl p-4 border ${s.bg} flex items-center gap-3`}>
            {s.dot && <span className="w-2.5 h-2.5 rounded-full bg-emerald-400 animate-pulse shrink-0" />}
            <div>
              <p className={`text-xl font-bold ${s.color}`}>{s.value}</p>
              <p className="text-xs text-slate-500">{s.label}</p>
            </div>
          </div>
        ))}
      </div>

      {/* Search Exams */}
      <div className="mb-4 relative">
        <Search className="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
        <input
          type="text"
          value={examSearch}
          onChange={(e) => setExamSearch(e.target.value)}
          placeholder="Search exams by title or ID..."
          className="w-full pl-10 pr-4 py-2.5 bg-[#131c2e] border border-[#1e2d47] rounded-xl text-sm text-slate-200 placeholder:text-slate-500 focus:outline-none focus:border-blue-500/50 transition-colors"
        />
      </div>

      {/* Exam Cards */}
      {loading ? (
        <div className="space-y-3">{[...Array(3)].map((_, i) => <div key={i} className="h-28 rounded-2xl skeleton" />)}</div>
      ) : examCards.length === 0 ? (
        <div className="glass rounded-2xl p-16 text-center border border-[#1e2d47]">
          <Activity className="w-12 h-12 text-slate-700 mx-auto mb-3" />
          <h3 className="text-base font-medium text-slate-300">No sessions yet</h3>
          <p className="text-slate-500 text-sm mt-1">When candidates start exams, they appear here.</p>
        </div>
      ) : (
        <div className="space-y-3">
          {examCards
            .filter((exam) => {
              const q = examSearch.trim().toLowerCase();
              if (!q) return true;
              return (
                exam.exam_title.toLowerCase().includes(q) ||
                String(exam.exam_id).includes(q)
              );
            })
            .map((exam) => (
            <button
              key={exam.exam_id}
              onClick={() => { setSelectedExam(exam); setStatusTab("active"); setSearch(""); }}
              className="w-full text-left glass rounded-2xl border border-[#1e2d47] hover:border-blue-500/40 hover:bg-[#0f1829] transition-all group p-5 flex items-center gap-5 cursor-pointer"
            >
              {/* Icon */}
              <div className="w-11 h-11 rounded-xl bg-blue-600/15 border border-blue-500/20 flex items-center justify-center shrink-0 group-hover:bg-blue-600/25 transition-colors">
                <BookOpen className="w-5 h-5 text-blue-400" />
              </div>

              {/* Title */}
              <div className="flex-1 min-w-0">
                <p className="font-semibold text-slate-200 group-hover:text-white transition-colors truncate">{exam.exam_title}</p>
                <p className="text-xs text-slate-500 mt-0.5">Exam #{exam.exam_id}</p>
              </div>

              {/* Stats row */}
              <div className="flex items-center gap-3 shrink-0">
                {exam.active > 0 && (
                  <span className="flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-emerald-950/40 text-emerald-400 border border-emerald-800/40">
                    <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                    {exam.active} active
                  </span>
                )}
                {exam.submitted > 0 && (
                  <span className="flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-blue-950/40 text-blue-400 border border-blue-800/40">
                    <CheckCircle className="w-3 h-3" /> {exam.submitted} done
                  </span>
                )}
                {exam.terminated > 0 && (
                  <span className="flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-slate-800/60 text-slate-400 border border-slate-700/40">
                    {exam.terminated} ended
                  </span>
                )}
                {exam.flagged > 0 && (
                  <span className="flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-red-950/40 text-red-400 border border-red-800/40">
                    <AlertTriangle className="w-3 h-3" /> {exam.flagged} flagged
                  </span>
                )}
                <span className="flex items-center gap-1 text-xs text-slate-500">
                  <Users className="w-3.5 h-3.5" /> {exam.total}
                </span>
                <ChevronLeft className="w-4 h-4 text-slate-600 group-hover:text-blue-400 rotate-180 transition-colors" />
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );

  // ─────────────────────────────────────────────
  // VIEW: Drill-in (exam sessions table)
  // ─────────────────────────────────────────────
  const DrillView = () => {
    if (!selectedExam) return null;
    return (
      <div className="p-8 max-w-6xl mx-auto">
        {/* Back + Header */}
        <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4 mb-6">
          <div>
            <button
              onClick={() => setSelectedExam(null)}
              className="flex items-center gap-1.5 text-xs text-slate-400 hover:text-blue-400 mb-3 transition-colors cursor-pointer"
            >
              <ChevronLeft className="w-3.5 h-3.5" /> Back to all exams
            </button>
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-xl bg-blue-600/20 border border-blue-500/30 flex items-center justify-center">
                <BookOpen className="w-4 h-4 text-blue-400" />
              </div>
              <div>
                <h1 className="text-xl font-bold text-slate-100">{selectedExam.exam_title}</h1>
                <p className="text-xs text-slate-500">Exam #{selectedExam.exam_id} · {selectedExam.total} candidate{selectedExam.total !== 1 ? "s" : ""}</p>
              </div>
              {selectedExam.flagged > 0 && (
                <span className="flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-red-950/40 text-red-400 border border-red-800/40 animate-pulse">
                  <AlertTriangle className="w-3 h-3" /> {selectedExam.flagged} flagged
                </span>
              )}
            </div>
          </div>
          <div className="flex items-center gap-3 mt-1">
            <button
              onClick={() => setAutoRefresh(!autoRefresh)}
              className={`flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-medium border transition-all ${
                autoRefresh ? "bg-blue-600/20 text-blue-400 border-blue-500/30" : "bg-[#131c2e] text-slate-400 border-[#1e2d47]"
              }`}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${autoRefresh ? "animate-spin" : ""}`} />
              {autoRefresh ? "Auto (5s)" : "Paused"}
            </button>
            <button onClick={() => fetchSessions(true)} className="p-2 text-slate-400 hover:text-slate-200 bg-[#131c2e] border border-[#1e2d47] rounded-xl hover:bg-[#1a273f] transition-all cursor-pointer">
              <RefreshCw className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Status Tabs */}
        <div className="flex items-center gap-2 mb-5 border-b border-[#1e2d47] pb-3 overflow-x-auto">
          {(["active", "submitted", "terminated", "all"] as const).map((tab) => {
            const icons: Record<string, React.ReactNode> = {
              active: <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />,
              submitted: <CheckCircle className="w-3.5 h-3.5 text-emerald-400" />,
              terminated: <AlertTriangle className="w-3.5 h-3.5 text-red-400" />,
              all: <Users className="w-3.5 h-3.5 text-slate-400" />,
            };
            const labels = { active: "Active", submitted: "Submitted", terminated: "Terminated", all: "All" };
            return (
              <button
                key={tab}
                onClick={() => setStatusTab(tab)}
                className={`flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold transition-all cursor-pointer ${
                  statusTab === tab
                    ? "bg-blue-600 text-white shadow-md shadow-blue-900/30"
                    : "bg-[#131c2e] text-slate-400 hover:text-slate-200 border border-[#1e2d47]"
                }`}
              >
                {icons[tab]}
                {labels[tab]}
                <span className="ml-1 px-1.5 py-0.5 rounded-full text-[10px] bg-black/30">{drillCounts[tab]}</span>
              </button>
            );
          })}
        </div>

        {/* Search */}
        <div className="relative mb-5">
          <Search className="w-4 h-4 absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-500" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by student name or email…"
            className="w-full pl-10 pr-4 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 placeholder-slate-500 focus:outline-none focus:border-blue-500/50"
          />
        </div>

        {/* Table */}
        {drillSessions.length === 0 ? (
          <div className="glass rounded-2xl p-12 text-center border border-[#1e2d47]">
            <Activity className="w-10 h-10 text-slate-700 mx-auto mb-3" />
            <h3 className="text-sm font-medium text-slate-300">
              {search ? "No sessions match your search" : `No ${statusTab === "all" ? "" : statusTab + " "}sessions`}
            </h3>
          </div>
        ) : (
          <div className="glass rounded-2xl overflow-hidden border border-[#1e2d47]">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#0b1220] border-b border-[#1e2d47] text-slate-500">
                <tr>
                  <th className="px-5 py-3.5 font-medium">Candidate</th>
                  <th className="px-5 py-3.5 font-medium">Status</th>
                  <th className="px-5 py-3.5 font-medium">Progress</th>
                  <th className="px-5 py-3.5 font-medium">Time</th>
                  <th className="px-5 py-3.5 font-medium">Strikes</th>
                  <th className="px-5 py-3.5 font-medium text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1e2d47]">
                {drillSessions.map((session) => {
                  const hb = getHeartbeatStatus(session.last_heartbeat_at);
                  const inactive = isInactive(session.status);
                  const submitted = isSubmitted(session.status);

                  return (
                    <tr key={session.session_id} className={`hover:bg-[#141c2e] transition-colors ${session.is_flagged ? "bg-red-950/5" : ""}`}>
                      {/* Candidate */}
                      <td className="px-5 py-3.5">
                        <div className="flex items-center gap-2.5">
                          <div className={`w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold shrink-0 ${
                            session.is_flagged ? "bg-red-600/20 border border-red-500/30 text-red-400" : "bg-blue-600/20 border border-blue-500/30 text-blue-400"
                          }`}>
                            {session.student_name[0]?.toUpperCase() || "S"}
                          </div>
                          <div>
                            <p className="font-semibold text-slate-200">{session.student_name}</p>
                            <p className="text-[11px] text-slate-500 font-mono">{session.student_email}</p>
                          </div>
                        </div>
                      </td>

                      {/* Status */}
                      <td className="px-5 py-3.5">
                        <div className="flex flex-col gap-1 items-start">
                          <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold border ${
                            session.status === "active" ? "text-emerald-400 bg-emerald-950/40 border-emerald-800/40"
                            : submitted ? "text-blue-400 bg-blue-950/40 border-blue-800/40"
                            : "text-red-400 bg-red-950/40 border-red-800/40"
                          }`}>
                            {session.status === "active" && <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />}
                            {statusLabel(session.status)}
                          </span>
                          {!inactive && (
                            <span className={`text-[10px] flex items-center gap-1 ${hb.cls}`}>
                              <hb.icon className="w-2.5 h-2.5" /> {hb.label}
                            </span>
                          )}
                        </div>
                      </td>

                      {/* Progress */}
                      <td className="px-5 py-3.5">
                        <p className="text-slate-300 flex items-center gap-1">
                          <FileCode className="w-3.5 h-3.5 text-blue-400" /> Q{session.current_question_order || 1}
                        </p>
                        <p className="text-[11px] text-slate-500 mt-0.5">
                          {session.drafts_count || 0} draft{session.drafts_count !== 1 ? "s" : ""} · {session.submissions_count || 0} sub{(session.submissions_count || 0) !== 1 ? "s" : ""}
                        </p>
                      </td>

                      {/* Time */}
                      <td className="px-5 py-3.5">
                        {inactive ? (
                          <div>
                            <p className="font-mono text-slate-300 text-xs">
                              {session.completed_at ? new Date(session.completed_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "Ended"}
                            </p>
                            <p className="text-[10px] text-slate-500">
                              {session.completed_at ? new Date(session.completed_at).toLocaleDateString() : ""}
                            </p>
                          </div>
                        ) : (
                          <span className={`font-mono font-bold text-xs ${session.seconds_remaining < 300 ? "text-red-400 animate-pulse" : "text-slate-200"}`}>
                            {formatRemaining(session.seconds_remaining)} left
                          </span>
                        )}
                      </td>

                      {/* Strikes */}
                      <td className="px-5 py-3.5">
                        <span className={`px-2 py-0.5 rounded text-[11px] font-bold font-mono border inline-block ${
                          session.max_violations === 0 ? "bg-emerald-950/40 border-emerald-800/40 text-emerald-400"
                          : (session.violation_count || 0) === 0 ? "bg-emerald-950/40 border-emerald-800/40 text-emerald-400"
                          : (session.violation_count || 0) >= (session.max_violations ?? 5) ? "bg-red-950/60 border-red-800 text-red-400 animate-pulse"
                          : "bg-amber-950/40 border-amber-800/40 text-amber-400"
                        }`}>
                          {session.max_violations === 0 ? "No limit" : `${session.violation_count || 0}/${session.max_violations ?? 5}`}
                        </span>
                        {session.is_flagged && (
                          <p className="text-[10px] text-red-400 font-semibold mt-1 flex items-center gap-1">
                            <AlertTriangle className="w-2.5 h-2.5" /> FLAGGED
                          </p>
                        )}
                      </td>

                      {/* Actions */}
                      <td className="px-5 py-3.5 text-right">
                        <div className="flex items-center justify-end gap-1.5">
                          {inactive ? (
                            <button
                              onClick={() => openReopenModal(session)}
                              className="px-2.5 py-1.5 rounded-lg text-[11px] font-bold bg-emerald-600/20 text-emerald-400 border border-emerald-500/40 hover:bg-emerald-600/30 transition-all flex items-center gap-1.5 cursor-pointer"
                            >
                              <Play className="w-3 h-3 fill-emerald-400" /> Resume
                            </button>
                          ) : (
                            <>
                              <button
                                onClick={() => handleExtend(session.session_id, session.student_name)}
                                className="px-2 py-1 rounded-lg text-[11px] font-medium bg-emerald-950/40 text-emerald-400 border border-emerald-800/40 hover:bg-emerald-900/50 transition-colors flex items-center gap-1 cursor-pointer"
                                title="Add 15 minutes"
                              >
                                <PlusCircle className="w-3 h-3" /> +15m
                              </button>
                              <button
                                onClick={() => handleTerminate(session.session_id, session.student_name)}
                                disabled={terminatingId === session.session_id}
                                className="px-2 py-1 rounded-lg text-[11px] font-medium bg-red-950/40 text-red-400 border border-red-800/40 hover:bg-red-900/50 transition-colors flex items-center gap-1 disabled:opacity-50 cursor-pointer"
                              >
                                <StopCircle className="w-3 h-3" /> Terminate
                              </button>
                            </>
                          )}
                          <button
                            onClick={() => handleReset(session.session_id, session.student_name)}
                            className="px-2 py-1 rounded-lg text-[11px] font-medium bg-blue-950/40 text-blue-400 border border-blue-800/40 hover:bg-blue-900/50 transition-colors flex items-center gap-1 cursor-pointer"
                          >
                            <RotateCcw className="w-3 h-3" /> Reset
                          </button>
                          <Link
                            href={`/admin/security?session_id=${session.session_id}`}
                            className="px-2 py-1 rounded-lg text-[11px] font-medium bg-[#131c2e] text-slate-300 border border-[#1e2d47] hover:border-slate-500 transition-colors flex items-center gap-1"
                          >
                            <ShieldAlert className="w-3 h-3 text-amber-400" /> Logs
                          </Link>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    );
  };

  return (
    <>
      {selectedExam ? <DrillView /> : <ExamListView />}

      {/* Reopen Modal */}
      {reopenModalSession && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="glass rounded-2xl w-full max-w-lg border border-[#1e2d47] overflow-hidden shadow-2xl">
            <div className="px-6 py-4 border-b border-[#1e2d47] flex items-center justify-between bg-[#0b1220]">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-xl bg-emerald-500/20 border border-emerald-500/30 flex items-center justify-center">
                  <Play className="w-4 h-4 fill-emerald-400 text-emerald-400" />
                </div>
                <div>
                  <h3 className="text-base font-semibold text-slate-100">Allow Student to Resume</h3>
                  <p className="text-xs text-slate-400">Candidate resumes with drafts intact</p>
                </div>
              </div>
              <button onClick={() => setReopenModalSession(null)} className="text-slate-500 hover:text-slate-300 p-1 rounded-lg cursor-pointer">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-6 space-y-4">
              <div className="p-4 rounded-xl bg-slate-900/80 border border-slate-800 space-y-2 text-xs">
                <div className="flex justify-between"><span className="text-slate-500">Candidate:</span><span className="font-semibold text-slate-200">{reopenModalSession.student_name}</span></div>
                <div className="flex justify-between"><span className="text-slate-500">Exam:</span><span className="font-semibold text-slate-200">{reopenModalSession.exam_title}</span></div>
                <div className="flex justify-between"><span className="text-slate-500">Status:</span><span className="font-semibold capitalize text-amber-400">{reopenModalSession.status}</span></div>
                <div className="flex justify-between"><span className="text-slate-500">Preserved:</span><span className="font-semibold text-emerald-400">✓ {reopenModalSession.drafts_count || 0} drafts saved</span></div>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-200 mb-1">Extra Time (Minutes)</label>
                <input type="number" min={0} max={180} value={reopenExtraMinutes} onChange={(e) => setReopenExtraMinutes(parseInt(e.target.value) || 0)}
                  className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50 font-mono" />
                <p className="text-[11px] text-slate-500 mt-1">Added on top of any remaining time from before submission.</p>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-200 mb-1">Proctor Note</label>
                <input type="text" value={reopenReason} onChange={(e) => setReopenReason(e.target.value)}
                  placeholder="e.g., Submitted by mistake / computer rebooted"
                  className="w-full px-3.5 py-2 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50" />
              </div>
              <label className="flex items-center gap-2.5 p-3 rounded-xl bg-slate-900/50 border border-slate-800 cursor-pointer">
                <input type="checkbox" checked={reopenResetViolations} onChange={(e) => setReopenResetViolations(e.target.checked)}
                  className="w-4 h-4 rounded text-blue-600 focus:ring-blue-500 bg-slate-800 border-slate-700" />
                <div className="text-xs">
                  <p className="font-semibold text-slate-200">Reset violation strikes & clear flags</p>
                  <p className="text-[11px] text-slate-500">Clears lockout so student can continue without re-termination.</p>
                </div>
              </label>
              <div className="flex items-center justify-end gap-3 pt-3 border-t border-[#1e2d47]">
                <button onClick={() => setReopenModalSession(null)} className="px-4 py-2 rounded-xl text-xs font-medium text-slate-400 hover:text-slate-200 bg-[#131c2e] border border-[#1e2d47] cursor-pointer">
                  Cancel
                </button>
                <button disabled={reopening} onClick={handleConfirmReopen}
                  className="px-5 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white flex items-center gap-2 transition-all shadow-md shadow-emerald-900/30 disabled:opacity-50 cursor-pointer">
                  {reopening ? <><RefreshCw className="w-3.5 h-3.5 animate-spin" /> Reopening…</> : <><CheckCircle2 className="w-3.5 h-3.5" /> Confirm & Allow Resume</>}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
